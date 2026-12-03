"""Optional AI vision extraction using the Claude API.

Enabled only when ANTHROPIC_API_KEY is set. When it is not set, or a call
fails, the app falls back to in-browser Tesseract OCR + the rule-based parser.
"""
from __future__ import annotations

import base64
import json
import logging
import os

log = logging.getLogger(__name__)

AI_FIELDS = [
    "name", "designation", "company", "mobile", "alt_mobile", "email", "website",
    "address", "city", "state", "country", "linkedin", "other_info", "raw_text",
]

SYSTEM_PROMPT = """You read photos of business / visiting cards and transcribe the contact details into structured fields.

Rules:
- Only use information that is printed on the card. If a field is not on the card, return an empty string for it. Do not guess, infer from the company name, or fill in plausible values.
- Copy names, designations and company names exactly as printed (keep the card's spelling).
- mobile: the primary mobile number; alt_mobile: a second mobile or other phone number. Keep the country code if printed, e.g. "+91 98200 12345".
- address: the full postal address as one line. city / state / country only when they are printed in the address. You may set country when an explicitly printed state unambiguously identifies it (e.g. "Maharashtra" -> "India").
- linkedin: a LinkedIn URL if printed.
- other_info: anything else useful printed on the card (fax, landline, GSTIN, tagline, social handles, extra e-mails), one item per line.
- raw_text: a plain transcription of all the text on the card(s), line by line.
- If two images are given, they are the front and back of the same card."""


def ai_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _schema() -> dict:
    return {
        "type": "object",
        "properties": {f: {"type": "string"} for f in AI_FIELDS},
        "required": AI_FIELDS,
        "additionalProperties": False,
    }


def extract_with_ai(image_paths: list[str]) -> dict:
    """Return extracted fields. Raises RuntimeError with a user-safe message on failure."""
    try:
        import anthropic
    except ImportError as exc:  # pragma: no cover - dependency missing
        raise RuntimeError("The 'anthropic' package is not installed.") from exc

    content: list[dict] = []
    for path in image_paths:
        with open(path, "rb") as fh:
            data = base64.standard_b64encode(fh.read()).decode("ascii")
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}})
    content.append({"type": "text", "text": "Extract the contact details from this business card."})

    client = anthropic.Anthropic(timeout=90.0)
    model = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
    try:
        response = client.beta.messages.create(
            model=model,
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": content}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _schema()}},
            # If the primary model declines, the API retries on a fallback model in the same call.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        raise RuntimeError("AI extraction failed: the API key was rejected.") from exc
    except anthropic.RateLimitError as exc:
        raise RuntimeError("AI extraction is rate limited right now; falling back to OCR.") from exc
    except anthropic.APIStatusError as exc:
        log.warning("Claude API error %s: %s", exc.status_code, exc.message)
        raise RuntimeError(f"AI extraction failed (API error {exc.status_code}).") from exc
    except anthropic.APIConnectionError as exc:
        raise RuntimeError("AI extraction failed: could not reach the API.") from exc

    if response.stop_reason == "refusal":
        raise RuntimeError("AI extraction declined this image; falling back to OCR.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("AI extraction response was cut off; falling back to OCR.")
    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError("AI extraction returned an unreadable response.") from exc
    return {f: str(data.get(f, "") or "").strip() for f in AI_FIELDS}
