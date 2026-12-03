"""Input validation and normalisation for contact data."""
from __future__ import annotations

import re

from .database import CONTACT_FIELDS

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
PHONE_ALLOWED_RE = re.compile(r"^[+\d\s().\-/]+$")
MAX_LEN = {"notes": 5000, "other_info": 5000, "address": 1000}


def clean_contact(payload: dict) -> tuple[dict, dict]:
    """Return (clean_data, errors). Only known fields are kept; strings are trimmed."""
    data: dict = {}
    errors: dict = {}
    for f in CONTACT_FIELDS:
        if f not in payload:
            continue
        v = payload.get(f)
        v = "" if v is None else str(v)
        v = v.strip() if f not in ("notes", "other_info") else v.strip("\n ")
        limit = MAX_LEN.get(f, 300)
        if len(v) > limit:
            errors[f] = f"Too long (max {limit} characters)."
        data[f] = v

    if data.get("email"):
        data["email"] = data["email"].lower()
        if not EMAIL_RE.match(data["email"]):
            errors["email"] = "Enter a valid e-mail address (e.g. name@company.com)."

    for f in ("mobile", "alt_mobile"):
        v = data.get(f)
        if v:
            digits = re.sub(r"\D", "", v)
            if not PHONE_ALLOWED_RE.match(v):
                errors[f] = "Phone numbers may contain only digits, spaces, +, -, ( ) and /."
            elif not 7 <= len(digits) <= 15:
                errors[f] = "Phone number must have 7 to 15 digits."
            elif v.count("+") > 1 or ("+" in v and not v.lstrip("(").startswith("+")):
                errors[f] = "'+' is only allowed at the start of the number."

    for f in ("website", "linkedin"):
        v = data.get(f)
        if v and (" " in v or "." not in v):
            errors[f] = "Enter a valid web address."
    if data.get("linkedin") and "linkedin." not in data["linkedin"].lower():
        errors["linkedin"] = "This does not look like a LinkedIn URL."
    return data, errors
