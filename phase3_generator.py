"""
Paáré — Phase 3: Removal Request Generator
--------------------------------------------
Supports single-item on-demand generation and concurrent batch generation
with automatic model fallback.
"""

import asyncio
from google.genai import types
from classifier import get_genai_client, PRIMARY_MODEL, FALLBACK_MODEL

GDPR_PROMPT = """
Write a formal GDPR Article 17 Right to Erasure request email.
Platform: {platform}
Content URL: {url}
Content description: {subject}
Legal basis: {legal_basis}

Include:
1. Subject line: "Erasure Request under GDPR Article 17 — Right to be Forgotten"
2. Identify sender as a data subject exercising legal rights
3. State the URL clearly
4. Cite GDPR Article 17 and grounds for erasure
5. Request confirmation within 30 days
6. Sign as "[Your Full Name]"

Write only the email. No extra commentary.
""".strip()

CCPA_PROMPT = """
Write a formal CCPA Section 1798.105 deletion request email.
Platform/Data Broker: {platform}
Listing URL: {url}
Content description: {subject}

Include:
1. Subject line: "CCPA Deletion Request — Section 1798.105"
2. Identify sender as a consumer invoking CCPA rights
3. State the listing URL clearly
4. Cite CCPA Section 1798.105
5. Request confirmation within 45 days
6. Sign as "[Your Full Name]"

Write only the email. No extra commentary.
""".strip()

MANUAL_PROMPT = """
Write a clear step-by-step instruction card for manually handling removal of content.
Platform: {platform}
Content URL: {url}
Content description: {subject}
Suggested action: {suggested_action}
Why it's difficult: {removability_reason}

Write practical numbered steps. Be honest about likelihood of success.
Keep it under 180 words. No extra commentary.
""".strip()

LOGIN_DELETE_PROMPT = """
Write a short step-by-step guide for logging into a platform and deleting content.
Platform: {platform}
Content URL: {url}
Content description: {subject}

Write numbered steps specific to this platform. Include direct URLs where possible.
Keep it under 150 words. No extra commentary.
""".strip()

PLATFORM_FORM_PROMPT = """
Write step-by-step instructions for submitting a content removal request through a platform's official form.
Platform: {platform}
Content URL: {url}
Content description: {subject}
Legal basis available: {legal_basis}

Include the direct link to the platform's removal form if known.
Write numbered steps. Keep it under 180 words. No extra commentary.
""".strip()


async def _call_ai(client, prompt: str) -> str:
    models_to_try = [PRIMARY_MODEL, FALLBACK_MODEL, PRIMARY_MODEL]
    for attempt, model_name in enumerate(models_to_try):
        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
                    ),
                ),
                timeout=18.0,
            )
            return response.text.strip()
        except Exception:
            if attempt < len(models_to_try) - 1:
                await asyncio.sleep(1.5 * (attempt + 1))

    raise RuntimeError("Our AI drafting service is temporarily busy. Please try again in a few seconds.")


async def generate_one_request(item: dict, client=None) -> dict:
    if client is None:
        client = get_genai_client()

    action = item.get("suggested_action", "manual_report")
    platform = item.get("platform", "Unknown")
    url = item.get("url", "")
    subject = item.get("subject", "")
    legal_basis = item.get("legal_basis", "None")
    removability_reason = item.get("removability_reason", "")

    if action == "not_removable" or item.get("removability") == "NONE":
        return {
            "url": url,
            "platform": platform,
            "output_type": "Protected / Not Removable",
            "action": "not_removable",
            "removability": item.get("removability", "NONE"),
            "content": (
                f"No automated removal request generated for {platform}.\n\n"
                f"Reason: {removability_reason}\n\n"
                "Recommended approach: Focus on publishing positive, up-to-date content "
                "(LinkedIn, personal site, GitHub) to push this result down in search rankings."
            ),
        }

    if action == "gdpr_email":
        prompt = GDPR_PROMPT.format(platform=platform, url=url, subject=subject, legal_basis=legal_basis)
        output_type = "GDPR Erasure Email"
    elif action == "ccpa_request":
        prompt = CCPA_PROMPT.format(platform=platform, url=url, subject=subject)
        output_type = "CCPA Deletion Request"
    elif action == "account_login_delete":
        prompt = LOGIN_DELETE_PROMPT.format(platform=platform, url=url, subject=subject)
        output_type = "Login & Delete Guide"
    elif action == "platform_form":
        prompt = PLATFORM_FORM_PROMPT.format(
            platform=platform, url=url, subject=subject, legal_basis=legal_basis
        )
        output_type = "Platform Form Instructions"
    else:
        prompt = MANUAL_PROMPT.format(
            platform=platform,
            url=url,
            subject=subject,
            suggested_action=action,
            removability_reason=removability_reason,
        )
        output_type = "Manual Instruction Card"

    content = await _call_ai(client, prompt)
    return {
        "url": url,
        "platform": platform,
        "output_type": output_type,
        "action": action,
        "removability": item.get("removability"),
        "content": content,
    }


async def generate_all_requests(scan_results: list[dict]) -> list[dict]:
    if not scan_results:
        return []
    client = get_genai_client()
    semaphore = asyncio.Semaphore(5)

    async def _bounded(item: dict) -> dict:
        async with semaphore:
            return await generate_one_request(item, client=client)

    return await asyncio.gather(*[_bounded(item) for item in scan_results])