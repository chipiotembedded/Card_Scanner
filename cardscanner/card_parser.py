"""Rule-based extraction of contact fields from raw OCR text of a business card.

The parser is deliberately conservative: a field is only filled when there is a
concrete signal for it (a regex match, a keyword, a known place name). When in
doubt the field is left blank so the user can fill it in on the review screen,
instead of the app inventing data.
"""
from __future__ import annotations

import re

FIELDS = [
    "name", "designation", "company", "mobile", "alt_mobile", "email",
    "website", "address", "city", "state", "country", "linkedin", "other_info",
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
LINKEDIN_RE = re.compile(
    r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/(?:in|company|pub)/[A-Za-z0-9_\-%./]+",
    re.I,
)
URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?[A-Za-z0-9](?:[A-Za-z0-9\-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9\-]+)*\.(?:com|net|org|in|co|io|ai|biz|info|us|uk|ae|sg|de|fr|au|ca|tech|app|dev|store|online|site|global|asia|eu)"
    r"(?:\.[A-Za-z]{2})?(?:/[^\s,;]*)?",
    re.I,
)
# Runs of characters that can make up a phone number.
PHONE_CANDIDATE_RE = re.compile(r"(?:\+|\(\+?)?\d[\d\s().\-/]{5,}\d")
PIN_RE = re.compile(r"\b\d{6}\b|\b\d{3}\s\d{3}\b")
ZIP_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")

LEGAL_SUFFIXES = [
    "pvt", "private limited", "ltd", "limited", "llp", "llc", "inc", "incorporated",
    "corp", "corporation", "co.", "gmbh", "plc", "s.a.", "ag", "pte",
]
COMPANY_SUFFIXES = [
    "pvt", "private", "ltd", "limited", "llp", "llc", "inc", "incorporated", "corp",
    "corporation", "co.", "company", "gmbh", "plc", "s.a.", "ag", "technologies",
    "technology", "solutions", "systems", "industries", "enterprises", "group",
    "services", "consultants", "consultancy", "consulting", "associates",
    "international", "labs", "infotech", "infosystems", "software", "telecom",
    "communications", "networks", "electronics", "engineering", "exports",
    "imports", "traders", "trading", "manufacturing", "pharma", "pharmaceuticals",
    "hospital", "clinic", "bank", "agency", "studio", "ventures", "holdings",
    "partners", "logistics", "builders", "developers", "motors", "foods", "textiles",
]

DESIGNATION_KEYWORDS = [
    "manager", "director", "engineer", "ceo", "cto", "cfo", "coo", "cio", "cmo",
    "founder", "co-founder", "president", "vice president", "vp", "head", "officer",
    "executive", "consultant", "partner", "proprietor", "owner", "chairman",
    "chairperson", "lead", "specialist", "analyst", "developer", "architect",
    "assistant", "associate", "coordinator", "supervisor", "advisor", "adviser",
    "administrator", "representative", "md", "managing", "gm", "agm", "dgm",
    "sales", "marketing", "accountant", "designer", "secretary", "trainee",
    "intern", "doctor", "dr.", "advocate", "lawyer", "attorney", "principal",
    "professor", "scientist", "technician", "operator", "incharge", "in-charge",
    "business development", "bdm", "bde", "hr", "procurement", "purchase",
]

ADDRESS_KEYWORDS = [
    "road", "rd", "street", "st.", "floor", "flr", "building", "bldg", "sector",
    "nagar", "plot", "suite", "ste", "avenue", "ave", "lane", "marg", "near",
    "opp", "opposite", "block", "phase", "area", "park", "tower", "complex",
    "estate", "colony", "chowk", "society", "apartment", "apt", "house", "no.",
    "unit", "industrial", "midc", "gidc", "highway", "hwy", "boulevard", "blvd",
    "drive", "dr.", "plaza", "mall", "market", "village", "district", "dist",
    "taluka", "post", "p.o", "po box", "zip", "pin", "pincode", "layout", "cross",
    "main", "bazar", "bazaar", "gali", "wing", "office", "shop", "survey",
]

INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa",
    "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
    "Odisha", "Orissa", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal", "Delhi",
    "Jammu and Kashmir", "Ladakh", "Puducherry", "Chandigarh",
]
US_STATES = [
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
    "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois",
    "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland",
    "Massachusetts", "Michigan", "Minnesota", "Mississippi", "Missouri", "Montana",
    "Nebraska", "Nevada", "New Hampshire", "New Jersey", "New Mexico", "New York",
    "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon", "Pennsylvania",
    "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah",
    "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming",
]
COUNTRIES = {
    "india": "India", "usa": "USA", "u.s.a": "USA", "united states": "USA",
    "united kingdom": "United Kingdom", "uk": "United Kingdom", "england": "United Kingdom",
    "uae": "UAE", "u.a.e": "UAE", "united arab emirates": "UAE", "singapore": "Singapore",
    "germany": "Germany", "france": "France", "canada": "Canada", "australia": "Australia",
    "japan": "Japan", "china": "China", "netherlands": "Netherlands", "italy": "Italy",
    "spain": "Spain", "saudi arabia": "Saudi Arabia", "qatar": "Qatar", "oman": "Oman",
    "kuwait": "Kuwait", "bahrain": "Bahrain", "nepal": "Nepal", "sri lanka": "Sri Lanka",
    "bangladesh": "Bangladesh", "malaysia": "Malaysia", "thailand": "Thailand",
    "indonesia": "Indonesia", "south africa": "South Africa", "kenya": "Kenya",
    "switzerland": "Switzerland", "sweden": "Sweden", "ireland": "Ireland",
    "new zealand": "New Zealand", "hong kong": "Hong Kong", "south korea": "South Korea",
}
CITIES = [
    # India
    "Mumbai", "Navi Mumbai", "Thane", "Pune", "Delhi", "New Delhi", "Noida",
    "Greater Noida", "Gurgaon", "Gurugram", "Faridabad", "Ghaziabad", "Bangalore",
    "Bengaluru", "Chennai", "Hyderabad", "Secunderabad", "Kolkata", "Ahmedabad",
    "Surat", "Vadodara", "Baroda", "Rajkot", "Jaipur", "Lucknow", "Kanpur", "Nagpur",
    "Indore", "Bhopal", "Patna", "Ludhiana", "Chandigarh", "Mohali", "Coimbatore",
    "Kochi", "Cochin", "Trivandrum", "Thiruvananthapuram", "Visakhapatnam",
    "Vijayawada", "Mysore", "Mysuru", "Mangalore", "Nashik", "Aurangabad",
    "Goa", "Panaji", "Bhubaneswar", "Guwahati", "Dehradun", "Ranchi", "Raipur",
    "Jodhpur", "Udaipur", "Agra", "Varanasi", "Amritsar", "Madurai", "Kolhapur",
    "Vapi", "Silvassa", "Daman", "Hosur", "Pimpri", "Chinchwad",
    # International
    "Dubai", "Abu Dhabi", "Sharjah", "Singapore", "London", "New York",
    "San Francisco", "Los Angeles", "Chicago", "Houston", "Boston", "Seattle",
    "Toronto", "Vancouver", "Sydney", "Melbourne", "Berlin", "Munich", "Frankfurt",
    "Paris", "Amsterdam", "Tokyo", "Shanghai", "Beijing", "Shenzhen", "Hong Kong",
    "Riyadh", "Doha", "Muscat", "Kathmandu", "Colombo", "Dhaka", "Kuala Lumpur",
    "Bangkok", "Jakarta",
]
STATE_TO_COUNTRY = {s.lower(): "India" for s in INDIAN_STATES}
STATE_TO_COUNTRY.update({s.lower(): "USA" for s in US_STATES})

MOBILE_LABEL_RE = re.compile(r"\b(mob(?:ile)?|cell|m\s*[:.]|whats\s*app|wa)\b", re.I)
OFFICE_LABEL_RE = re.compile(r"\b(tel|ph(?:one)?|off(?:ice)?|o\s*[:.]|landline|board|direct)\b", re.I)
FAX_LABEL_RE = re.compile(r"\bfax\b", re.I)
LABEL_PREFIX_RE = re.compile(
    r"^\s*(?:e-?mail|email\s*id|mail|e|web(?:site)?|w|url|mob(?:ile)?|m|cell|tel|ph(?:one)?|"
    r"p|t|off(?:ice)?|o|fax|f|add(?:ress)?|a|addr)\s*[:.\-]\s*",
    re.I,
)
GST_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]\b")


def empty_result() -> dict:
    return {f: "" for f in FIELDS}


def _clean_line(line: str) -> str:
    line = line.replace("—", "-").replace("–", "-").replace("|", " ")
    line = re.sub(r"[•·*~^`]+", " ", line)
    line = re.sub(r"\s+", " ", line)
    return line.strip(" .,;:-_'\"")


def _normalise_email_text(text: str) -> str:
    # OCR frequently inserts spaces around '@' and '.' inside e-mail addresses.
    text = re.sub(r"\s*@\s*", "@", text)
    text = re.sub(r"(@[A-Za-z0-9\-]+)\s*\.\s*([A-Za-z]{2,})", r"\1.\2", text)
    text = text.replace("(at)", "@").replace("[at]", "@")
    # "anil. mehta@x.com" -> "anil.mehta@x.com" (OCR adds a space after dots)
    text = re.sub(r"([A-Za-z0-9])\.\s+(?=[A-Za-z0-9._%+\-]*@)", r"\1.", text)
    # "www. example.com" -> "www.example.com"
    text = re.sub(r"\b(www)\s*\.\s+", r"\1.", text, flags=re.I)
    return text


def digits_of(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _format_phone(raw: str) -> str:
    raw = raw.strip()
    plus = raw.lstrip("(").startswith("+")
    d = digits_of(raw)
    if plus:
        return "+" + d
    return d


def _extract_phones(lines: list[str]) -> tuple[list[tuple[str, str]], set[int]]:
    """Return [(number, kind)] where kind is mobile/office/fax/unknown, and line indexes used."""
    phones: list[tuple[str, str]] = []
    used: set[int] = set()
    for idx, line in enumerate(lines):
        if EMAIL_RE.search(line) or GST_RE.search(line):
            continue
        found_here = False
        for m in PHONE_CANDIDATE_RE.finditer(line):
            chunk = m.group(0)
            # A chunk may contain several numbers separated by '/' or ',' (e.g. "98200 12345 / 98201 54321").
            for part in re.split(r"\s*/\s*|\s*,\s*", chunk):
                d = digits_of(part)
                if not (8 <= len(d) <= 15):
                    continue
                if PIN_RE.fullmatch(part.strip()):
                    continue
                kind = "unknown"
                prefix = line[: m.start()]
                if FAX_LABEL_RE.search(prefix) or FAX_LABEL_RE.search(line) and not MOBILE_LABEL_RE.search(line):
                    kind = "fax"
                elif MOBILE_LABEL_RE.search(line):
                    kind = "mobile"
                elif OFFICE_LABEL_RE.search(line):
                    kind = "office"
                else:
                    core = d[-10:]
                    # Indian mobiles are 10 digits starting with 6-9.
                    if len(core) == 10 and core[0] in "6789" and (len(d) == 10 or d.startswith("91") or d.startswith("0")):
                        kind = "mobile"
                number = _format_phone(part)
                if all(digits_of(p)[-10:] != d[-10:] for p, _ in phones):
                    phones.append((number, kind))
                    found_here = True
        if found_here:
            used.add(idx)
    return phones, used


def _is_name_like(line: str) -> bool:
    if not line or len(line) > 40 or any(ch.isdigit() for ch in line):
        return False
    if "@" in line or URL_RE.search(line):
        return False
    words = [w for w in re.split(r"\s+", line) if w]
    if not (2 <= len(words) <= 4):
        return False
    letters = sum(ch.isalpha() for ch in line)
    if letters / max(1, len(line.replace(" ", ""))) < 0.85:
        return False
    # Each word should start with a capital (Title Case or ALL CAPS), allowing initials like "A." or "K".
    for w in words:
        w0 = w.strip(".,")
        if not w0:
            continue
        if not w0[0].isupper():
            return False
    return True


def _contains_keyword(line: str, keywords: list[str]) -> bool:
    low = " " + line.lower() + " "
    for kw in keywords:
        if kw.endswith("."):
            if re.search(r"(?<![a-z])" + re.escape(kw), low):
                return True
        elif re.search(r"(?<![a-z])" + re.escape(kw) + r"(?![a-z])", low):
            return True
    return False


def _find_place(text: str, names: list[str]) -> str:
    best = ""
    for n in names:
        if re.search(r"(?<![A-Za-z])" + re.escape(n) + r"(?![A-Za-z])", text, re.I):
            if len(n) > len(best):  # prefer the most specific match ("Navi Mumbai" over "Mumbai")
                best = n
    return best


def _looks_meaningful(line: str) -> bool:
    """Filter out OCR noise from logos, borders and stripes (e.g. "I --TTT", "~~ ||")."""
    compact = line.replace(" ", "")
    if len(compact) < 3:
        return False
    alnum = sum(ch.isalnum() for ch in compact)
    if alnum / len(compact) < 0.7:
        return False
    words = re.findall(r"[A-Za-z0-9]{3,}", line)
    return any(len(set(w.lower())) > 1 for w in words)


def parse_card_text(text: str) -> dict:
    """Parse OCR text (front and back concatenated) into structured contact fields."""
    result = empty_result()
    if not text or not text.strip():
        return result

    text = _normalise_email_text(text)
    lines = [_clean_line(l) for l in text.splitlines()]
    lines = [l for l in lines if len(l) >= 2]
    used: set[int] = set()

    # --- e-mail ---------------------------------------------------------------------------
    emails: list[str] = []
    for i, l in enumerate(lines):
        for m in EMAIL_RE.finditer(l):
            e = m.group(0).strip(".").lower()
            if e not in emails:
                emails.append(e)
            used.add(i)
    if emails:
        result["email"] = emails[0]

    # --- LinkedIn -------------------------------------------------------------------------
    for i, l in enumerate(lines):
        m = LINKEDIN_RE.search(l.replace(" ", ""))
        if m:
            url = m.group(0)
            if not url.lower().startswith("http"):
                url = "https://" + url
            result["linkedin"] = url
            used.add(i)
            break

    # --- website --------------------------------------------------------------------------
    email_domains = {e.split("@", 1)[1] for e in emails}
    for i, l in enumerate(lines):
        if "linkedin" in l.lower():
            continue
        for m in URL_RE.finditer(l):
            start = m.start()
            if start > 0 and l[start - 1] == "@":
                continue  # part of an e-mail address
            cand = m.group(0).rstrip(".,/")
            if "@" in cand:
                continue
            result["website"] = cand
            used.add(i)
            break
        if result["website"]:
            break

    # --- phones ---------------------------------------------------------------------------
    phones, phone_lines = _extract_phones(lines)
    used |= phone_lines
    mobiles = [p for p, k in phones if k == "mobile"]
    others = [p for p, k in phones if k in ("office", "unknown")]
    faxes = [p for p, k in phones if k == "fax"]
    ordered = mobiles + others
    if ordered:
        result["mobile"] = ordered[0]
    if len(ordered) > 1:
        result["alt_mobile"] = ordered[1]
    extra_info: list[str] = []
    for p in ordered[2:]:
        extra_info.append(f"Phone: {p}")
    for p in faxes:
        extra_info.append(f"Fax: {p}")

    # --- GST / tax ids are useful "other info" ------------------------------------------------
    for i, l in enumerate(lines):
        m = GST_RE.search(l.replace(" ", ""))
        if m:
            extra_info.append(f"GSTIN: {m.group(0)}")
            used.add(i)

    # --- address --------------------------------------------------------------------------
    addr_idx: list[int] = []
    for i, l in enumerate(lines):
        if i in used:
            continue
        stripped = LABEL_PREFIX_RE.sub("", l)
        has_pin = bool(PIN_RE.search(stripped)) or bool(ZIP_RE.search(stripped) and re.search(r"[A-Za-z]", stripped))
        has_place = bool(_find_place(stripped, CITIES) or _find_place(stripped, INDIAN_STATES + US_STATES)
                         or _find_place(stripped, list(COUNTRIES.values())))
        if _contains_keyword(stripped, ADDRESS_KEYWORDS) or has_pin or (has_place and ("," in stripped or len(stripped.split()) <= 4)):
            # Don't swallow obvious company or designation lines.
            if _contains_keyword(stripped, COMPANY_SUFFIXES) and not has_pin and not re.search(r"\d", stripped):
                continue
            addr_idx.append(i)
    if addr_idx:
        # keep the largest block of (nearly) consecutive address lines
        blocks: list[list[int]] = [[addr_idx[0]]]
        for i in addr_idx[1:]:
            if i - blocks[-1][-1] <= 2:
                blocks[-1].append(i)
            else:
                blocks.append([i])
        block = max(blocks, key=len)
        parts = [LABEL_PREFIX_RE.sub("", lines[i]).strip(" ,") for i in block]
        result["address"] = ", ".join(p for p in parts if p)
        used |= set(block)

    addr_text = result["address"]
    if addr_text:
        state = _find_place(addr_text, INDIAN_STATES + US_STATES)
        result["state"] = state
        city = _find_place(addr_text, CITIES)
        if city and city.lower() != state.lower():
            result["city"] = city
        else:
            # "<City> - 411001" / "<City> 411001" pattern
            m = re.search(r"([A-Z][A-Za-z]+(?:\s[A-Z][A-Za-z]+)?)\s*[-,]?\s*\d{3}\s?\d{3}\b", addr_text)
            if m and m.group(1).lower() not in {s.lower() for s in INDIAN_STATES} and not _contains_keyword(m.group(1), ADDRESS_KEYWORDS):
                result["city"] = m.group(1)
        country = ""
        low = addr_text.lower()
        for key, val in COUNTRIES.items():
            if re.search(r"(?<![a-z])" + re.escape(key) + r"(?![a-z])", low):
                country = val
                break
        if not country and state:
            country = STATE_TO_COUNTRY.get(state.lower(), "")
        result["country"] = country

    # --- designation ----------------------------------------------------------------------
    desig_idx = None
    for i, l in enumerate(lines):
        if i in used or len(l) > 60 or re.search(r"\d", l):
            continue
        if _contains_keyword(l, DESIGNATION_KEYWORDS) and not _contains_keyword(l, LEGAL_SUFFIXES):
            desig_idx = i
            result["designation"] = l
            used.add(i)
            break

    # --- company --------------------------------------------------------------------------
    company_idx = None
    for keywords in (LEGAL_SUFFIXES, COMPANY_SUFFIXES):
        for i, l in enumerate(lines):
            if i in used or len(l) > 70:
                continue
            if _contains_keyword(l, keywords):
                company_idx = i
                result["company"] = l
                used.add(i)
                break
        if company_idx is not None:
            break
    if company_idx is None:
        # Match a line against the e-mail / website domain, e.g. "ACME" <-> acme.com
        domains = list(email_domains)
        if result["website"]:
            domains.append(re.sub(r"^(https?://)?(www\.)?", "", result["website"], flags=re.I))
        generic = {"gmail", "yahoo", "hotmail", "outlook", "rediffmail", "icloud", "live", "aol", "protonmail", "zoho"}
        stems = {d.split(".")[0].lower() for d in domains if d} - generic
        for i, l in enumerate(lines):
            if i in used:
                continue
            squashed = re.sub(r"[^a-z0-9]", "", l.lower())
            if squashed and any(len(s) >= 3 and (s in squashed or squashed in s) for s in stems):
                company_idx = i
                result["company"] = l
                used.add(i)
                break

    # --- name -----------------------------------------------------------------------------
    candidates = [i for i, l in enumerate(lines) if i not in used and _is_name_like(l)
                  and not _contains_keyword(l, COMPANY_SUFFIXES + ADDRESS_KEYWORDS)]
    name_idx = None
    if candidates:
        local_parts = [re.sub(r"[^a-z]", "", e.split("@")[0]) for e in emails]

        def score(i: int) -> int:
            s = 0
            l = lines[i]
            if desig_idx is not None and abs(i - desig_idx) == 1:
                s += 5 if i < desig_idx else 3
            tokens = [re.sub(r"[^a-z]", "", t.lower()) for t in l.split()]
            for lp in local_parts:
                if lp and any(len(t) >= 3 and t in lp for t in tokens):
                    s += 4
            if i < 4:
                s += 1
            if l.istitle():
                s += 1
            return s

        best = max(candidates, key=score)
        # Only accept a weak candidate if it is the only plausible one.
        if score(best) >= 2 or len(candidates) == 1:
            name_idx = best
            result["name"] = re.sub(r"\s+", " ", lines[best]).strip()
            used.add(best)

    # Designation fallback: line directly below the name that is short and alphabetic.
    if not result["designation"] and name_idx is not None and name_idx + 1 < len(lines):
        nxt = lines[name_idx + 1]
        if (name_idx + 1) not in used and not re.search(r"\d|@", nxt) and len(nxt) <= 40 \
                and not _contains_keyword(nxt, COMPANY_SUFFIXES) and _contains_keyword(nxt, DESIGNATION_KEYWORDS):
            result["designation"] = nxt
            used.add(name_idx + 1)

    # --- leftovers --------------------------------------------------------------------------
    for e in emails[1:]:
        extra_info.append(f"Email: {e}")
    for i, l in enumerate(lines):
        if i not in used and _looks_meaningful(l):
            extra_info.append(l)
    result["other_info"] = "\n".join(extra_info)
    return result
