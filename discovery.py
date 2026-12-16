"""
Paáré — Phase 1: 3-Layer Hybrid Digital Footprint Discovery
-------------------------------------------------------------
Layer 1: Direct async profile URL probing across major platforms (100% precision)
Layer 2: Multi-backend metasearch (DDGS backend="auto" + optional Brave Search API)
Layer 3: Local relevance scoring & noise filtering before AI classification
"""

import os
import re
import asyncio
from urllib.parse import urlparse
from ddgs import DDGS
import httpx

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Direct profile templates for deterministic username verification
PROFILE_TEMPLATES = [
    ("GitHub", "https://github.com/{u}", ["not found", "page not found"]),
    ("Reddit", "https://www.reddit.com/user/{u}", ["page not found", "nobody on reddit goes by that name"]),
    ("Medium", "https://medium.com/@{u}", ["page not found", "404"]),
    ("Dev.to", "https://dev.to/{u}", ["page not found", "404"]),
    ("Pinterest", "https://www.pinterest.com/{u}/", ["page not found"]),
    ("Linktree", "https://linktr.ee/{u}", ["page not found", "doesn't exist"]),
    ("About.me", "https://about.me/{u}", ["page not found"]),
    ("Gravatar", "https://gravatar.com/{u}", ["page not found"]),
    ("Keybase", "https://keybase.io/{u}", ["not a keybase user"]),
    ("TikTok", "https://www.tiktok.com/@{u}", ["couldn't find this account"]),
    ("Vimeo", "https://vimeo.com/{u}", ["sorry, we couldn’t find that page", "page not found"]),
    ("SoundCloud", "https://soundcloud.com/{u}", ["we can't find that user"]),
    ("GitLab", "https://gitlab.com/{u}", ["sign in", "404"]),
    ("Hugging Face", "https://huggingface.co/{u}", ["404"]),
    ("Hashnode", "https://hashnode.com/@{u}", ["404", "page not found"]),
]

NOISE_DOMAINS = {
    "google.com",
    "bing.com",
    "duckduckgo.com",
    "yahoo.com",
    "w3.org",
    "schema.org",
}


def _normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}".rstrip("/")
    return clean.lower()


def _is_valid_result_url(url: str) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    domain = urlparse(url).netloc.lower().replace("www.", "")
    if not domain or any(domain == nd or domain.endswith("." + nd) for nd in NOISE_DOMAINS):
        return False
    return True


async def _probe_single_profile(
    client: httpx.AsyncClient, platform: str, username: str, template: str, not_found_markers: list[str]
) -> dict | None:
    url = template.format(u=username)
    try:
        resp = await client.get(url, follow_redirects=True)
        if resp.status_code != 200:
            return None

        # Verify we didn't get redirected to a generic login or search page
        final_path = urlparse(str(resp.url)).path.lower()
        if any(bad in final_path for bad in ["/login", "/signin", "/404", "/search"]):
            return None

        html_head = resp.text[:4000].lower()
        title_match = re.search(r"<title[^>]*>(.*?)</title>", resp.text[:4000], re.IGNORECASE | re.DOTALL)
        page_title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else f"{username} on {platform}"

        if any(marker in html_head for marker in not_found_markers):
            return None

        return {
            "url": url,
            "page_title": page_title[:140],
            "snippet": f"Verified active {platform} profile matching exact handle @{username}.",
            "source_layer": "direct_probe",
            "relevance_score": 10,
            "confidence": "EXACT",
        }
    except Exception:
        return None


async def _fetch_github_repos(client: httpx.AsyncClient, username: str) -> list[dict]:
    """Fetches public repositories from GitHub's unauthenticated REST API."""
    api_url = f"https://api.github.com/users/{username}/repos?sort=updated&per_page=8"
    try:
        resp = await client.get(api_url, headers={"Accept": "application/vnd.github+json"})
        if resp.status_code != 200:
            return []
        repos = resp.json()
        results = []
        for repo in repos:
            html_url = repo.get("html_url")
            full_name = repo.get("full_name", "")
            desc = repo.get("description") or "Public GitHub repository"
            if html_url:
                results.append({
                    "url": html_url,
                    "page_title": f"GitHub Repo: {full_name}",
                    "snippet": f"{desc} (Language: {repo.get('language') or 'N/A'})",
                    "source_layer": "direct_probe",
                    "relevance_score": 9,
                    "confidence": "EXACT",
                })
        return results
    except Exception:
        return []


async def _probe_usernames(usernames: list[str]) -> list[dict]:
    if not usernames:
        return []

    clean_handles = []
    for u in usernames:
        handle = u.strip().lstrip("@")
        if handle and len(handle) >= 2 and handle.lower() not in [h.lower() for h in clean_handles]:
            clean_handles.append(handle)

    if not clean_handles:
        return []

    limits = httpx.Limits(max_connections=15, max_keepalive_connections=10)
    async with httpx.AsyncClient(
        timeout=6.5,
        headers={"User-Agent": USER_AGENT},
        limits=limits,
    ) as client:
        profile_tasks = [
            _probe_single_profile(client, platform, handle, template, markers)
            for handle in clean_handles
            for platform, template, markers in PROFILE_TEMPLATES
        ]
        repo_tasks = [_fetch_github_repos(client, handle) for handle in clean_handles]

        raw_profiles, *repo_lists = await asyncio.gather(
            asyncio.gather(*profile_tasks),
            *repo_tasks,
        )

        combined = [r for r in raw_profiles if r is not None]
        for repo_batch in repo_lists:
            combined.extend(repo_batch)
        return combined


async def _fetch_github_repos(client: httpx.AsyncClient, username: str) -> list[dict]:
    """Fetches public repositories from GitHub's unauthenticated REST API."""
    api_url = f"https://api.github.com/users/{username}/repos?sort=updated&per_page=8"
    try:
        resp = await client.get(api_url, headers={"Accept": "application/vnd.github+json"})
        if resp.status_code != 200:
            return []
        repos = resp.json()
        results = []
        for repo in repos:
            html_url = repo.get("html_url")
            full_name = repo.get("full_name", "")
            desc = repo.get("description") or "Public GitHub repository"
            if html_url:
                results.append({
                    "url": html_url,
                    "page_title": f"GitHub Repo: {full_name}",
                    "snippet": f"{desc} (Language: {repo.get('language') or 'N/A'})",
                    "source_layer": "direct_probe",
                    "relevance_score": 9,
                    "confidence": "EXACT",
                })
        return results
    except Exception:
        return []


async def _probe_usernames(usernames: list[str]) -> list[dict]:
    if not usernames:
        return []

    clean_handles = []
    for u in usernames:
        handle = u.strip().lstrip("@")
        if handle and len(handle) >= 2 and handle.lower() not in [h.lower() for h in clean_handles]:
            clean_handles.append(handle)

    if not clean_handles:
        return []

    limits = httpx.Limits(max_connections=15, max_keepalive_connections=10)
    async with httpx.AsyncClient(
        timeout=6.5,
        headers={"User-Agent": USER_AGENT},
        limits=limits,
    ) as client:
        tasks = [
            _probe_single_profile(client, platform, handle, template, markers)
            for handle in clean_handles
            for platform, template, markers in PROFILE_TEMPLATES
        ]
        raw = await asyncio.gather(*tasks)
        return [r for r in raw if r is not None]


def _build_queries(name: str, usernames: list[str], email: str, location: str, deep: bool) -> list[str]:
    queries = []
    clean_name = name.strip()
    clean_loc = location.strip()
    clean_email = email.strip()

    if clean_name:
        queries.append(f'"{clean_name}"')
        if clean_loc:
            queries.append(f'"{clean_name}" "{clean_loc}"')
        # Profiles across major networks
        queries.append(f'"{clean_name}" (site:linkedin.com OR site:instagram.com OR site:x.com OR site:facebook.com)')
        # Individual posts, articles, comments & mentions
        queries.append(
            f'"{clean_name}" (site:reddit.com/r/ OR site:medium.com OR site:dev.to OR site:news.ycombinator.com OR site:quora.com)'
        )
        queries.append(f'"{clean_name}" ("by {clean_name}" OR "posted by" OR "author" OR "commented")')

    for u in usernames:
        handle = u.strip().lstrip("@")
        if handle:
            queries.append(f'"{handle}"')
            # Handle-specific posts, threads & repos
            queries.append(
                f'"{handle}" (site:reddit.com/r/ OR site:x.com/*/status/ OR site:github.com/{handle}/ OR site:dev.to/{handle}/)'
            )

    if clean_email:
        queries.append(f'"{clean_email}"')

    if deep and clean_name:
        deep_sites = [
            "site:reddit.com",
            "site:tiktok.com",
            "site:medium.com",
            "site:github.com",
            "site:youtube.com",
        ]
        for site in deep_sites:
            queries.append(f'"{clean_name}" {site}')

    seen = set()
    unique_queries = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            unique_queries.append(q)
    return unique_queries[:12]


async def _search_brave(query: str, api_key: str, max_results: int = 8) -> list[dict]:
    url = "https://api.search.brave.com/res/v1/web/search"
    headers = {
        "Accept": "application/json",
        "X-Subscription-Token": api_key,
    }
    params = {"q": query, "count": max_results}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, headers=headers, params=params)
            if resp.status_code != 200:
                return []
            data = resp.json()
            web_results = data.get("web", {}).get("results", [])
            return [
                {
                    "url": r.get("url", ""),
                    "page_title": r.get("title", ""),
                    "snippet": r.get("description", ""),
                    "source_layer": "brave_api",
                }
                for r in web_results
                if _is_valid_result_url(r.get("url", ""))
            ]
    except Exception:
        return []


def _search_ddgs_sync(query: str, max_results: int = 8) -> list[dict]:
    try:
        raw = DDGS(timeout=8).text(query, max_results=max_results, backend="auto")
        return [
            {
                "url": r.get("href", ""),
                "page_title": r.get("title", ""),
                "snippet": r.get("body", ""),
                "source_layer": "metasearch",
            }
            for r in (raw or [])
            if _is_valid_result_url(r.get("href", ""))
        ]
    except Exception:
        return []


def _score_relevance(
    item: dict, name: str, usernames: list[str], email: str, location: str
) -> tuple[int, str]:
    """
    Scores how strongly a search result actually belongs to the target user.
    Returns (score, confidence_tier). Score 0 means noise and gets dropped.
    """
    if item.get("source_layer") == "direct_probe":
        return 10, "EXACT"

    haystack = f"{item.get('url', '')} {item.get('page_title', '')} {item.get('snippet', '')}".lower()
    score = 0

    clean_email = email.strip().lower()
    if clean_email and clean_email in haystack:
        score += 8

    for u in usernames:
        handle = u.strip().lstrip("@").lower()
        if len(handle) >= 3 and handle in haystack:
            score += 7

    clean_name = name.strip().lower()
    name_tokens = [t for t in re.split(r"\s+", clean_name) if len(t) >= 2]

    if clean_name and clean_name in haystack:
        score += 5
    elif name_tokens and all(tok in haystack for tok in name_tokens):
        score += 4
    elif len(name_tokens) >= 2 and sum(1 for tok in name_tokens if tok in haystack) >= len(name_tokens) - 1:
        # Partial token match only counts if location/keyword also appears
        if location and location.strip().lower() in haystack:
            score += 3

    clean_loc = location.strip().lower()
    if clean_loc and clean_loc in haystack and score > 0:
        score += 2

    if score >= 7:
        return score, "EXACT"
    if score >= 4:
        return score, "LIKELY"
    if score >= 3:
        return score, "POSSIBLE"
    return 0, "NOISE"


async def discover_async(
    name: str,
    usernames: list[str] | None = None,
    email: str = "",
    location: str = "",
    deep: bool = False,
) -> list[dict]:
    usernames = usernames or []
    queries = _build_queries(name, usernames, email, location, deep)
    brave_key = os.environ.get("BRAVE_API_KEY", "").strip()

    # Run Layer 1 (direct username probing) and Layer 2 (search queries) concurrently
    probe_task = asyncio.create_task(_probe_usernames(usernames))

    search_tasks = []
    for q in queries:
        if brave_key:
            search_tasks.append(_search_brave(q, brave_key, max_results=8))
        else:
            search_tasks.append(asyncio.to_thread(_search_ddgs_sync, q, 8))

    probe_results, *search_batches = await asyncio.gather(probe_task, *search_tasks)

    # Merge, deduplicate, and score relevance
    merged: dict[str, dict] = {}

    for item in probe_results:
        norm = _normalize_url(item["url"])
        merged[norm] = item

    for batch in search_batches:
        for item in batch:
            norm = _normalize_url(item["url"])
            if norm in merged:
                continue
            score, confidence = _score_relevance(item, name, usernames, email, location)
            if score == 0:
                continue  # Discard false-positive noise before Gemini
            item["relevance_score"] = score
            item["confidence"] = confidence
            merged[norm] = item

    ranked = sorted(merged.values(), key=lambda x: x.get("relevance_score", 0), reverse=True)
    return ranked[:45]


def discover(
    name: str,
    usernames: list[str] | None = None,
    email: str = "",
    location: str = "",
    deep: bool = False,
) -> list[dict]:
    """Synchronous wrapper for CLI compatibility."""
    return asyncio.run(discover_async(name, usernames, email, location, deep))