"""
Paáré — REST API & Web UI Server
---------------------------------
Hosts both the FastAPI endpoints and the static HTML/CSS/JS frontend.
"""

import warnings
warnings.filterwarnings("ignore")

from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from discovery import discover
from discovery import discover_async
from classifier import classify_urls
from phase3_generator import generate_one_request, generate_all_requests

limiter = Limiter(key_func=get_remote_address)

app = FastAPI(
    title="Paáré API",
    description="AI-powered digital footprint removal tool",
    version="2.1.0",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(__file__).parent / "frontend"


# ─── Request Models ───────────────────────────────────────────────────────────

class ScanRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    usernames: list[str] = []
    email: str = ""
    location: str = ""
    deep: bool = False


class ClassifyRequest(BaseModel):
    urls: list[dict]
    context: dict = {}


class GenerateOneRequest(BaseModel):
    item: dict


class GenerateRequest(BaseModel):
    scan_results: list[dict]

# ─── Health & API Routes ──────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/discover")
@limiter.limit("15/hour")
async def discover_endpoint(request: Request, body: ScanRequest):
    try:
        results = await discover_async(
            name=body.name,
            usernames=body.usernames,
            email=body.email,
            location=body.location,
            deep=body.deep,
        )
        return {
            "success": True,
            "name": body.name,
            "total": len(results),
            "urls": results,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/classify")
@limiter.limit("20/hour")
async def classify_endpoint(request: Request, body: ClassifyRequest):
    if not body.urls:
        raise HTTPException(status_code=400, detail="No URLs provided")
    try:
        results = await classify_urls(body.urls, query_context=body.context)
        return {
            "success": True,
            "total": len(results),
            "summary": {
                "HIGH": sum(1 for r in results if r.get("removability") == "HIGH"),
                "MEDIUM": sum(1 for r in results if r.get("removability") == "MEDIUM"),
                "LOW": sum(1 for r in results if r.get("removability") == "LOW"),
                "NONE": sum(1 for r in results if r.get("removability") == "NONE"),
            },
            "results": results,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/generate-one")
@limiter.limit("60/hour")
async def generate_one_endpoint(request: Request, body: GenerateOneRequest):
    if not body.item:
        raise HTTPException(status_code=400, detail="No item provided")
    try:
        result = await generate_one_request(body.item)
        return {
            "success": True,
            "request": result,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/generate")
@limiter.limit("15/hour")
async def generate_endpoint(request: Request, body: GenerateRequest):
    if not body.scan_results:
        raise HTTPException(status_code=400, detail="No scan results provided")
    try:
        output = await generate_all_requests(body.scan_results)
        return {
            "success": True,
            "total": len(output),
            "requests": output,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/scan")
@limiter.limit("8/hour")
async def full_scan(request: Request, body: ScanRequest):
    try:
        urls = await run_in_threadpool(
            discover,
            name=body.name,
            usernames=body.usernames,
            email=body.email,
            location=body.location,
            deep=body.deep,
        )
        if not urls:
            return {
                "success": True,
                "name": body.name,
                "total_discovered": 0,
                "summary": {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "NONE": 0},
                "urls": [],
                "classifications": [],
                "removal_requests": [],
            }

        classifications = await classify_urls(urls)
        removal_requests = await generate_all_requests(classifications)

        return {
            "success": True,
            "name": body.name,
            "total_discovered": len(urls),
            "summary": {
                "HIGH": sum(1 for r in classifications if r.get("removability") == "HIGH"),
                "MEDIUM": sum(1 for r in classifications if r.get("removability") == "MEDIUM"),
                "LOW": sum(1 for r in classifications if r.get("removability") == "LOW"),
                "NONE": sum(1 for r in classifications if r.get("removability") == "NONE"),
            },
            "urls": urls,
            "classifications": classifications,
            "removal_requests": removal_requests,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ─── Frontend Static & Legal Page Routes ──────────────────────────────────────

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

    @app.get("/")
    def serve_frontend():
        return FileResponse(FRONTEND_DIR / "index.html")

    @app.get("/terms")
    def serve_terms():
        return FileResponse(FRONTEND_DIR / "terms.html")

    @app.get("/privacy")
    def serve_privacy():
        return FileResponse(FRONTEND_DIR / "privacy.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)