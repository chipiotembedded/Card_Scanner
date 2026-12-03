"""SQLite persistence for contacts."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone

from flask import current_app, g

CONTACT_FIELDS = [
    "name", "designation", "company", "mobile", "alt_mobile", "email", "website",
    "address", "city", "state", "country", "linkedin", "other_info", "notes",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL DEFAULT '',
    designation  TEXT NOT NULL DEFAULT '',
    company      TEXT NOT NULL DEFAULT '',
    mobile       TEXT NOT NULL DEFAULT '',
    alt_mobile   TEXT NOT NULL DEFAULT '',
    email        TEXT NOT NULL DEFAULT '',
    website      TEXT NOT NULL DEFAULT '',
    address      TEXT NOT NULL DEFAULT '',
    city         TEXT NOT NULL DEFAULT '',
    state        TEXT NOT NULL DEFAULT '',
    country      TEXT NOT NULL DEFAULT '',
    linkedin     TEXT NOT NULL DEFAULT '',
    other_info   TEXT NOT NULL DEFAULT '',
    notes        TEXT NOT NULL DEFAULT '',
    front_image  TEXT NOT NULL DEFAULT '',
    back_image   TEXT NOT NULL DEFAULT '',
    raw_text     TEXT NOT NULL DEFAULT '',
    extraction_source TEXT NOT NULL DEFAULT '',
    phone_digits TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contacts_email   ON contacts(email);
CREATE INDEX IF NOT EXISTS idx_contacts_company ON contacts(company COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_contacts_created ON contacts(created_at);
"""

SORTABLE = {
    "name": "name COLLATE NOCASE",
    "company": "company COLLATE NOCASE",
    "designation": "designation COLLATE NOCASE",
    "city": "city COLLATE NOCASE",
    "email": "email COLLATE NOCASE",
    "created_at": "created_at",
    "id": "id",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(current_app.config["DATABASE"])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(path: str) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def phone_key(value: str) -> str:
    """Comparable form of a phone number: the last 10 digits."""
    d = re.sub(r"\D", "", value or "")
    return d[-10:] if len(d) >= 7 else ""


def _phone_digits(data: dict) -> str:
    return " ".join(re.sub(r"\D", "", data.get(k, "") or "") for k in ("mobile", "alt_mobile")).strip()


def row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d.pop("phone_digits", None)
    d["contact_code"] = f"BC-{d['id']:05d}"
    d["front_image_url"] = f"/uploads/{d['front_image']}" if d["front_image"] else ""
    d["back_image_url"] = f"/uploads/{d['back_image']}" if d["back_image"] else ""
    return d


def create_contact(data: dict, images: dict, raw_text: str = "", source: str = "") -> dict:
    db = get_db()
    ts = now_iso()
    values = {f: data.get(f, "") for f in CONTACT_FIELDS}
    values.update(
        front_image=images.get("front", ""), back_image=images.get("back", ""),
        raw_text=raw_text, extraction_source=source,
        phone_digits=_phone_digits(values), created_at=ts, updated_at=ts,
    )
    cols = ", ".join(values)
    marks = ", ".join(f":{k}" for k in values)
    cur = db.execute(f"INSERT INTO contacts ({cols}) VALUES ({marks})", values)
    db.commit()
    return get_contact(cur.lastrowid)


def get_contact(contact_id: int) -> dict | None:
    row = get_db().execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    return row_to_dict(row) if row else None


def update_contact(contact_id: int, data: dict, images: dict | None = None) -> dict | None:
    existing = get_contact(contact_id)
    if not existing:
        return None
    values = {f: data[f] for f in CONTACT_FIELDS if f in data}
    if images:
        if images.get("front"):
            values["front_image"] = images["front"]
        if images.get("back"):
            values["back_image"] = images["back"]
    merged = {**existing, **values}
    values["phone_digits"] = _phone_digits(merged)
    values["updated_at"] = now_iso()
    sets = ", ".join(f"{k} = :{k}" for k in values)
    get_db().execute(f"UPDATE contacts SET {sets} WHERE id = :id", {**values, "id": contact_id})
    get_db().commit()
    return get_contact(contact_id)


def delete_contact(contact_id: int) -> dict | None:
    existing = get_contact(contact_id)
    if existing:
        get_db().execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
        get_db().commit()
    return existing


def find_duplicates(data: dict, exclude_id: int | None = None) -> list[dict]:
    """Contacts sharing an e-mail address or any phone number with `data`."""
    email = (data.get("email") or "").strip().lower()
    phones = {p for p in (phone_key(data.get("mobile", "")), phone_key(data.get("alt_mobile", ""))) if p}
    if not email and not phones:
        return []
    clauses, params = [], []
    if email:
        clauses.append("lower(email) = ?")
        params.append(email)
    for p in phones:
        clauses.append("phone_digits LIKE ?")
        params.append(f"%{p}%")
    sql = f"SELECT * FROM contacts WHERE ({' OR '.join(clauses)})"
    if exclude_id:
        sql += " AND id != ?"
        params.append(exclude_id)
    rows = get_db().execute(sql, params).fetchall()
    out = []
    for r in rows:
        d = row_to_dict(r)
        reasons = []
        if email and d["email"].lower() == email:
            reasons.append("email")
        if phones & {phone_key(d["mobile"]), phone_key(d["alt_mobile"])} - {""}:
            reasons.append("phone")
        if reasons:  # LIKE can over-match; confirm in Python
            d["match_on"] = reasons
            out.append(d)
    return out


def _filters(args: dict) -> tuple[str, list]:
    clauses, params = [], []
    q = (args.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        sub = ["name LIKE ?", "company LIKE ?", "email LIKE ?", "designation LIKE ?",
               "city LIKE ?", "mobile LIKE ?", "alt_mobile LIKE ?"]
        params += [like] * len(sub)
        digits = re.sub(r"\D", "", q)
        if len(digits) >= 3:
            sub.append("phone_digits LIKE ?")
            params.append(f"%{digits}%")
        clauses.append("(" + " OR ".join(sub) + ")")
    company = (args.get("company") or "").strip()
    if company:
        clauses.append("company = ? COLLATE NOCASE")
        params.append(company)
    city = (args.get("city") or "").strip()
    if city:
        clauses.append("city = ? COLLATE NOCASE")
        params.append(city)
    if args.get("date_from"):
        clauses.append("substr(created_at, 1, 10) >= ?")
        params.append(args["date_from"])
    if args.get("date_to"):
        clauses.append("substr(created_at, 1, 10) <= ?")
        params.append(args["date_to"])
    ids = args.get("ids")
    if ids:
        id_list = [int(i) for i in str(ids).split(",") if i.strip().isdigit()]
        if id_list:
            clauses.append(f"id IN ({','.join('?' * len(id_list))})")
            params += id_list
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def list_contacts(args: dict, paginate: bool = True) -> dict:
    db = get_db()
    where, params = _filters(args)
    sort = SORTABLE.get(args.get("sort") or "created_at", "created_at")
    order = "ASC" if (args.get("order") or "desc").lower() == "asc" else "DESC"
    total = db.execute(f"SELECT COUNT(*) FROM contacts {where}", params).fetchone()[0]
    sql = f"SELECT * FROM contacts {where} ORDER BY {sort} {order}, id {order}"
    page, per_page = 1, total or 1
    if paginate:
        try:
            page = max(1, int(args.get("page") or 1))
            per_page = min(200, max(1, int(args.get("per_page") or 25)))
        except ValueError:
            page, per_page = 1, 25
        sql += " LIMIT ? OFFSET ?"
        params = params + [per_page, (page - 1) * per_page]
    rows = db.execute(sql, params).fetchall()
    return {"items": [row_to_dict(r) for r in rows], "total": total, "page": page, "per_page": per_page}


def stats() -> dict:
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    scanned = db.execute("SELECT COUNT(*) FROM contacts WHERE front_image != '' OR back_image != ''").fetchone()[0]
    companies = db.execute(
        "SELECT COUNT(DISTINCT lower(trim(company))) FROM contacts WHERE trim(company) != ''"
    ).fetchone()[0]
    week = db.execute(
        "SELECT COUNT(*) FROM contacts WHERE created_at >= datetime('now', '-7 days')"
    ).fetchone()[0]
    recent = [row_to_dict(r) for r in db.execute("SELECT * FROM contacts ORDER BY created_at DESC, id DESC LIMIT 6")]
    top = [dict(r) for r in db.execute(
        "SELECT company, COUNT(*) AS count FROM contacts WHERE trim(company) != '' "
        "GROUP BY lower(trim(company)) ORDER BY count DESC, company LIMIT 6"
    )]
    return {"total_contacts": total, "total_scanned": scanned, "total_companies": companies,
            "added_this_week": week, "recent": recent, "top_companies": top}


def distinct_values(column: str) -> list[str]:
    assert column in ("company", "city")
    rows = get_db().execute(
        f"SELECT MIN({column}) AS v FROM contacts WHERE trim({column}) != '' "
        f"GROUP BY lower(trim({column})) ORDER BY v COLLATE NOCASE"
    ).fetchall()
    return [r["v"] for r in rows]
