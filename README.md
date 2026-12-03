# CardVault – Business Card Scanner & Contact Manager

A mobile-friendly web app that scans visiting/business cards with your phone camera, extracts the contact details with OCR (or optional AI vision), and stores them in a SQLite database. You can search, edit, de-duplicate and export them to Excel or CSV.

## Features

| Area | What it does |
|---|---|
| **Scanning** | Opens the phone's rear camera inside the app, with a card-shaped guide frame. Also accepts gallery uploads (JPG/JPEG/PNG). Scans the front and the optional back. |
| **Auto-crop** | Finds the card against the background and crops to it. You can still adjust the crop by hand and rotate the image. |
| **Extraction** | *Default:* Tesseract.js OCR runs in the browser, and a rule-based parser on the server sorts the text into fields. *Optional:* Claude vision extraction when `ANTHROPIC_API_KEY` is set. If it fails, the app falls back to OCR. Fields the card does not show stay blank. |
| **Review** | Shows every field in an editable form with phone and e-mail validation. Save or cancel. The original card image is stored with the contact. |
| **Database** | SQLite (`data/contacts.db`) with card images in `data/uploads/`. Data is kept across page refreshes and server restarts. Nothing is held only in the browser. |
| **Dashboard** | Cards scanned, total contacts, companies, contacts added this week, recently added contacts, top companies. |
| **Contacts** | Search by name, company, phone, e-mail, designation or city. Phone search ignores formatting. Filter by company, city and date range. Sortable columns, pagination, multi-select, bulk delete. |
| **Duplicates** | Before saving, checks for a matching e-mail or phone number. Phone numbers match on the last 10 digits, so `+91 98765 43210` matches `098765-43210`. You choose to **update the existing contact** (blank fields don't overwrite) or **save it as a separate contact**. |
| **Export** | Excel (.xlsx, styled, phone numbers stored as text, frozen header, auto-filter), CSV (UTF-8 with BOM for Excel), all contacts, the current filter or the selected rows. Full backup as a .zip of the database and all card images. |

## Quick start

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
python run.py
```

Open http://127.0.0.1:5000. Browsers only allow the camera on HTTPS or on this computer itself.

### Using it from your phone (same Wi-Fi)

```bash
python run.py --https
```

Open the `https://<LAN-IP>:5000` URL it prints, accept the self-signed certificate warning, and allow camera access.

### Optional: AI vision extraction

```bash
export ANTHROPIC_API_KEY=sk-ant-...
```

With a key set, card images go to the Claude API (model `claude-opus-5-5` by default; override it with `CLAUDE_MODEL`). The request turns on server-side refusal fallback. AI extraction handles stylised fonts, logos and unusual layouts much better than Tesseract. **Card images leave your server when this is on**, and each scan is billed. Without the key, everything runs locally apart from loading the OCR library and language data from the jsDelivr CDN.

### Optional: password protection

```bash
export APP_USERNAME=admin APP_PASSWORD='choose-a-strong-one'
```

This turns on HTTP Basic auth for every page and API call. **Set it before exposing the app outside your own machine.** Without it, anyone who can reach the URL can read and export every contact.

## Production

```bash
gunicorn -w 2 -b 127.0.0.1:8000 "cardscanner:create_app()"
```

Put it behind an HTTPS reverse proxy (nginx or Caddy). Keep `client_max_body_size` at 25M or more. Back up the `data/` directory, or set `DATA_DIR` to point somewhere else.

## Tests

```bash
pip install -r requirements-dev.txt && pytest -q
```

The tests cover the parser, the full scan → parse → save flow, validation, duplicate detection and merge, search/filter/sort, edit/delete with image cleanup, xlsx/csv/selected export, backup, and path-traversal protection.

## Architecture

```
cardscanner/
  __init__.py      Flask app + REST API (scan upload, parse, CRUD, stats, export, backup, optional basic auth)
  database.py      SQLite schema, queries, duplicate detection, stats
  card_parser.py   OCR text -> structured fields (regex + keyword + place-name heuristics)
  ai_extractor.py  Optional Claude vision extraction with JSON-schema output
  validation.py    Server-side field validation/normalisation
  exporters.py     openpyxl Excel, CSV, zip backup
templates/index.html  Single-page UI (Bootstrap 5)
static/js/scanner.js  Camera (getUserMedia, rear camera), card detection/crop, OCR preprocessing, Tesseract.js
static/js/app.js      Routing, dashboard, scan workflow, contacts table, modals, export
```

### API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/config` | `{ai_enabled}` |
| POST | `/api/scan` | multipart `front`, `back` → stores temp images, runs AI if enabled |
| POST | `/api/parse` | `{text}` → parsed fields |
| GET | `/api/contacts` | `q, company, city, date_from, date_to, ids, sort, order, page, per_page` |
| POST | `/api/contacts` | create; returns **409** with `duplicates` unless `force: true` |
| GET/PUT/DELETE | `/api/contacts/<id>` | read / update (`merge: true` to merge a new scan) / delete |
| POST | `/api/contacts/check-duplicates` | duplicate lookup |
| POST | `/api/contacts/bulk-delete` | `{ids: [...]}` |
| GET | `/api/stats`, `/api/filters` | dashboard numbers, filter dropdown values |
| GET | `/api/export?format=xlsx\|csv` | same filters as the list, plus `ids` |
| GET | `/api/backup` | zip of the DB and the images |

## Known limitations

- **Tesseract OCR accuracy depends on the photo.** It handles flat, well-lit cards with plain fonts well. It struggles with glossy or embossed cards, script fonts, text over images, and very small print. The review screen exists for that reason. Use AI extraction if most of your cards are designer cards.
- The parser's heuristics are tuned for English cards, with Indian, US and common international address formats. Names in unusual layouts may not be detected, and the field is then left blank.
- Auto-crop finds the card's bounding box but does not correct perspective. Photograph the card from straight above, or adjust the crop by hand.
- Basic auth covers a single user. Multi-user accounts would need a proper user model.
- Moving to PostgreSQL or Supabase means rewriting `database.py`. The SQL is plain and portable, apart from `datetime('now', ...)` in `stats()`.
