"""
Paáré — Phase 2: AI Classification & Entity Verification Engine
----------------------------------------------------------------
Chunked async classification with target-identity verification,
automatic model fallback, and local rule backup.
"""

import os
import json
import asyncio
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-3.6-flash"


def get_genai_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        config_path = Path("config.json")
        if config_path.exists():
            with open(config_path, "r", encoding="utf-8") as f:
                api_key = json.load(f).get("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError("Service configuration is incomplete. Please contact the administrator.")
    return genai.Client(api_key=api_key)


class ClassificationItem(BaseModel):
    url: str
    is_target_match: bool = Field(
        description="True if this URL likely belongs to or mentions the target person; False if it is clearly a different person or unrelated noise"
    )
    confidence: Literal["EXACT", "LIKELY", "POSSIBLE"] = Field(
        description="EXACT if handle/email/verified profile matches; LIKELY if full name + context matches; POSSIBLE if name-only match"
    )
    platform: str = Field(description="e.g. Instagram, X, Reddit, GitHub, LinkedIn, News, Data Broker")
    content_type: Literal[
        "social_post",
        "photo",
        "video",
        "profile",
        "news_article",
        "forum_post",
        "data_broker",
        "other",
    ]
    subject: str = Field(description="Plain-English 1-sentence summary of what this link is")
    removability: Literal["HIGH", "MEDIUM", "LOW", "NONE"]
    removability_reason: str = Field(description="1-2 friendly sentences explaining why it can or cannot be removed")
    legal_basis: str = Field(description="e.g. GDPR Article 17, CCPA 1798.105, Platform Rules, None")
    suggested_action: Literal[
        "gdpr_email",
        "ccpa_request",
        "platform_form",
        "account_login_delete",
        "dmca",
        "manual_report",
        "not_removable",
    ]
    priority: int = Field(ge=1, le=5, description="1 = urgent, 5 = minimal")
    notes: str = Field(description="Helpful tip for the user")


SYSTEM_INSTRUCTION = """
You are the identity-verification and classification engine inside "Paáré", a digital footprint cleanup tool.
You will be given target person details (Name, Usernames, Email, Location/Keyword) and a list of candidate URLs.

1. First verify identity:
   - Set is_target_match=false ONLY when the snippet/title clearly belongs to a completely different individual (e.g., wrong profession/country that contradicts the target) or generic dictionary/spam pages.
   - If the handle or email matches, set is_target_match=true and confidence="EXACT".
   - If the full name and location/keyword match, set confidence="LIKELY".
   - If only the name matches without extra context, set is_target_match=true and confidence="POSSIBLE".

2. Score removability in plain English:
   - HIGH: Easy to remove (user's own profile/post or strong GDPR/CCPA erasure right)
   - MEDIUM: Removable via platform support/privacy form
   - LOW: Harder manual opt-out (data brokers / third-party directories)
   - NONE: Protected public records or journalism
""".strip()


def _heuristic_fallback(chunk: list[dict]) -> list[dict]:
    results = []
    for item in chunk:
        url = item.get("url", "")
        title = item.get("page_title") or url
        domain = urlparse(url).netloc.lower().replace("www.", "")
        conf = item.get("confidence", "POSSIBLE")

        if any(b in domain for b in ["spokeo", "beenverified", "whitepages", "radaris"]):
            results.append({
                "url": url,
                "is_target_match": True,
                "confidence": conf,
                "platform": domain.split(".")[0].title(),
                "content_type": "data_broker",
                "subject": f"People-search directory listing: {title[:90]}",
                "removability": "LOW",
                "removability_reason": "Data brokers aggregate public records and usually require an opt-out or CCPA deletion request.",
                "legal_basis": "CCPA 1798.105 / Opt-Out Policy",
                "suggested_action": "ccpa_request",
                "priority": 4,
                "notes": "Use the generated opt-out letter or visit the broker's privacy opt-out page.",
            })
        elif any(s in domain for s in ["instagram", "twitter", "x.com", "facebook", "linkedin", "tiktok", "reddit", "github", "medium"]):
            platform_name = "X (Twitter)" if "x.com" in domain or "twitter" in domain else domain.split(".")[0].title()
            results.append({
                "url": url,
                "is_target_match": True,
                "confidence": conf,
                "platform": platform_name,
                "content_type": "profile",
                "subject": title[:110],
                "removability": "HIGH",
                "removability_reason": "If this belongs to your account, you can delete it directly or request erasure under GDPR Article 17.",
                "legal_basis": "GDPR Article 17 / Platform Rules",
                "suggested_action": "account_login_delete",
                "priority": 2,
                "notes": "Log into the account to delete directly, or send a privacy erasure request.",
            })
        else:
            results.append({
                "url": url,
                "is_target_match": True,
                "confidence": conf,
                "platform": domain or "Web Page",
                "content_type": "other",
                "subject": title[:110],
                "removability": "MEDIUM",
                "removability_reason": "You can contact the site owner or request Google search de-indexing if it exposes private details.",
                "legal_basis": "GDPR Article 17 / Site Policy",
                "suggested_action": "gdpr_email",
                "priority": 3,
                "notes": "Review the page to confirm it refers to you before sending a request.",
            })
    return results


async def _classify_chunk(
    client: genai.Client, chunk: list[dict], query_context: dict | None = None
) -> list[dict]:
    ctx = query_context or {}
    ctx_header = (
        f"Target Person -> Name: {ctx.get('name') or 'Unknown'} | "
        f"Usernames: {', '.join(ctx.get('usernames') or []) or 'None'} | "
        f"Email: {ctx.get('email') or 'None'} | "
        f"Location/Keyword: {ctx.get('location') or 'None'}\n"
    )

    items_text = ""
    for i, item in enumerate(chunk, 1):
        items_text += f"\n[{i}] URL: {item['url']}"
        if item.get("confidence"):
            items_text += f" (Pre-scan signal: {item['confidence']})"
        if item.get("page_title"):
            items_text += f"\n    Title: {item['page_title']}"
        if item.get("snippet"):
            items_text += f"\n    Snippet: {item['snippet'][:260]}"
        items_text += "\n"

    prompt = f"{ctx_header}\nVerify and classify these {len(chunk)} candidate URL(s):\n{items_text}"

    models_to_try = [PRIMARY_MODEL, FALLBACK_MODEL, PRIMARY_MODEL]
    for attempt, model_name in enumerate(models_to_try):
        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_INSTRUCTION,
                        response_mime_type="application/json",
                        response_schema=list[ClassificationItem],
                        thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    ),
                ),
                timeout=18.0,
            )
            parsed = json.loads(response.text)
            # Preserve pre-scan EXACT confidence for direct profile probes
            pre_conf = {c["url"]: c.get("confidence") for c in chunk}
            for row in parsed:
                if pre_conf.get(row.get("url")) == "EXACT":
                    row["confidence"] = "EXACT"
                    row["is_target_match"] = True
            return [r for r in parsed if r.get("is_target_match", True)]
        except Exception:
            if attempt < len(models_to_try) - 1:
                await asyncio.sleep(1.5 * (attempt + 1))

    return _heuristic_fallback(chunk)


async def classify_urls(
    urls_with_context: list[dict], query_context: dict | None = None
) -> list[dict]:
    if not urls_with_context:
        return []

    client = get_genai_client()
    chunk_size = 8
    chunks = [
        urls_with_context[i : i + chunk_size]
        for i in range(0, len(urls_with_context), chunk_size)
    ]
    results_nested = await asyncio.gather(
        *[_classify_chunk(client, c, query_context=query_context) for c in chunks]
    )
    return [item for sublist in results_nested for item in sublist]