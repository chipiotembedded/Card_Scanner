"""Excel / CSV export and full database backup."""
from __future__ import annotations

import csv
import io
import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

COLUMNS = [
    ("contact_code", "Contact ID", 12),
    ("name", "Person Name", 24),
    ("designation", "Designation", 24),
    ("company", "Company Name", 28),
    ("mobile", "Mobile Number", 18),
    ("alt_mobile", "Alternate Number", 18),
    ("email", "Email", 30),
    ("website", "Website", 26),
    ("linkedin", "LinkedIn", 30),
    ("address", "Address", 45),
    ("city", "City", 16),
    ("state", "State", 16),
    ("country", "Country", 14),
    ("other_info", "Other Information", 35),
    ("notes", "Notes", 35),
    ("created_at", "Date Added", 18),
    ("updated_at", "Last Updated", 18),
    ("front_image_url", "Card Image (Front)", 40),
    ("back_image_url", "Card Image (Back)", 40),
]


def _fmt_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return iso or ""


def _row(contact: dict, base_url: str) -> list[str]:
    out = []
    for key, _, _ in COLUMNS:
        v = contact.get(key, "") or ""
        if key in ("created_at", "updated_at"):
            v = _fmt_date(v)
        elif key.endswith("_image_url") and v:
            v = base_url.rstrip("/") + v
        out.append(v)
    return out


def to_xlsx(contacts: list[dict], base_url: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Contacts"
    header_fill = PatternFill("solid", fgColor="0B2A5B")
    ws.append([label for _, label, _ in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 28
    for c in contacts:
        ws.append(_row(c, base_url))
    wrap = Alignment(vertical="top", wrap_text=True)
    for idx, (key, _, width) in enumerate(COLUMNS, start=1):
        letter = get_column_letter(idx)
        ws.column_dimensions[letter].width = width
        for cell in ws[letter][1:]:
            cell.alignment = wrap
            # Keep phone numbers as text so Excel doesn't turn them into 9.82E+09
            cell.number_format = "@"
            if key.endswith("_image_url") and cell.value:
                cell.hyperlink = cell.value
                cell.font = Font(color="1D4ED8", underline="single")
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{max(1, len(contacts) + 1)}"

    summary = wb.create_sheet("Summary")
    summary.append(["Exported at", datetime.now().strftime("%Y-%m-%d %H:%M")])
    summary.append(["Total contacts", len(contacts)])
    summary.append(["Distinct companies", len({(c.get('company') or '').strip().lower() for c in contacts} - {""})])
    summary.column_dimensions["A"].width = 22
    summary.column_dimensions["B"].width = 22
    for cell in summary["A"]:
        cell.font = Font(bold=True)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(contacts: list[dict], base_url: str) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([label for _, label, _ in COLUMNS])
    for c in contacts:
        writer.writerow(_row(c, base_url))
    # UTF-8 BOM so Excel opens non-ASCII names correctly
    return ("﻿" + buf.getvalue()).encode("utf-8")


def backup_zip(db_path: str, upload_dir: str) -> str:
    """Create a zip with a consistent snapshot of the SQLite DB plus all card images. Returns a temp file path."""
    fd, zip_path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    snap_fd, snap_path = tempfile.mkstemp(suffix=".db")
    os.close(snap_fd)
    try:
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(snap_path)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(snap_path, "contacts.db")
            if os.path.isdir(upload_dir):
                for name in sorted(os.listdir(upload_dir)):
                    full = os.path.join(upload_dir, name)
                    if os.path.isfile(full):
                        zf.write(full, f"card_images/{name}")
    finally:
        os.remove(snap_path)
    return zip_path
