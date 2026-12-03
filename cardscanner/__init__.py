"""Business Card Scanner - Flask application factory."""
from __future__ import annotations

import base64
import hmac
import io
import os
import re
import time
import uuid
from datetime import datetime

from flask import Flask, Response, abort, after_this_request, jsonify, render_template, request, send_file, send_from_directory
from PIL import Image, ImageOps, UnidentifiedImageError

from . import database as db
from .ai_extractor import ai_enabled, extract_with_ai
from .card_parser import parse_card_text
from .exporters import backup_zip, to_csv, to_xlsx
from .validation import clean_contact

ALLOWED_FORMATS = {"JPEG", "PNG", "MPO"}  # MPO = multi-picture JPEG some phones produce
TEMP_ID_RE = re.compile(r"^[0-9a-f]{32}$")
MAX_IMAGE_SIDE = 2000
TEMP_TTL_SECONDS = 24 * 3600


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=False,
                template_folder="../templates", static_folder="../static")
    data_dir = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(app.root_path), "data"))
    app.config.update(
        DATA_DIR=data_dir,
        DATABASE=os.path.join(data_dir, "contacts.db"),
        UPLOAD_DIR=os.path.join(data_dir, "uploads"),
        MAX_CONTENT_LENGTH=25 * 1024 * 1024,
        APP_USERNAME=os.environ.get("APP_USERNAME", ""),
        APP_PASSWORD=os.environ.get("APP_PASSWORD", ""),
    )
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    os.makedirs(_temp_dir(app), exist_ok=True)
    db.init_db(app.config["DATABASE"])
    app.teardown_appcontext(db.close_db)

    # ---------------------------------------------------------------- optional login
    @app.before_request
    def _basic_auth():
        user, pw = app.config["APP_USERNAME"], app.config["APP_PASSWORD"]
        if not pw:
            return None
        auth = request.authorization
        if auth and hmac.compare_digest(auth.username or "", user) and hmac.compare_digest(auth.password or "", pw):
            return None
        return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Card Scanner"'})

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(self)")
        return resp

    # ---------------------------------------------------------------- pages
    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/uploads/<path:filename>")
    def uploads(filename):
        if not re.fullmatch(r"[0-9a-f]{32}\.jpg", filename):
            abort(404)
        return send_from_directory(app.config["UPLOAD_DIR"], filename, max_age=86400)

    @app.get("/api/temp-image/<temp_id>")
    def temp_image(temp_id):
        path = _temp_path(app, temp_id)
        if not path or not os.path.exists(path):
            abort(404)
        return send_file(path, mimetype="image/jpeg")

    # ---------------------------------------------------------------- scanning
    @app.get("/api/config")
    def config():
        return jsonify(ai_enabled=ai_enabled())

    @app.post("/api/scan")
    def scan():
        """Store the captured card image(s) and, if configured, run AI extraction.

        multipart/form-data: front (required), back (optional).
        Response: {temp: {front, back}, fields|null, source, ai_error}
        """
        _cleanup_temp(app)
        if "front" not in request.files:
            return jsonify(error="Please capture or upload the front of the card."), 400
        temp: dict[str, str] = {}
        for side in ("front", "back"):
            f = request.files.get(side)
            if not f or not f.filename and not f.mimetype:
                continue
            try:
                temp[side] = _store_temp_image(app, f.read())
            except ValueError as exc:
                return jsonify(error=f"{side.title()} image: {exc}"), 400
        result = {"temp": temp, "fields": None, "raw_text": "", "source": "", "ai_error": ""}
        if ai_enabled() and request.form.get("extract", "1") != "0":
            try:
                paths = [_temp_path(app, temp[s]) for s in ("front", "back") if s in temp]
                fields = extract_with_ai(paths)
                result["raw_text"] = fields.pop("raw_text", "")
                result["fields"] = fields
                result["source"] = "ai"
            except RuntimeError as exc:
                result["ai_error"] = str(exc)
        return jsonify(result)

    @app.post("/api/parse")
    def parse():
        """Parse raw OCR text (from Tesseract.js in the browser) into fields."""
        payload = request.get_json(silent=True) or {}
        text = str(payload.get("text") or "")[:20000]
        return jsonify(fields=parse_card_text(text), source="ocr")

    # ---------------------------------------------------------------- contacts
    @app.get("/api/contacts")
    def list_contacts():
        return jsonify(db.list_contacts(request.args))

    @app.get("/api/contacts/<int:cid>")
    def get_contact(cid):
        c = db.get_contact(cid)
        return jsonify(c) if c else (jsonify(error="Contact not found."), 404)

    @app.post("/api/contacts/check-duplicates")
    def check_duplicates():
        payload = request.get_json(silent=True) or {}
        exclude = payload.get("exclude_id")
        return jsonify(duplicates=db.find_duplicates(payload, int(exclude) if exclude else None))

    @app.post("/api/contacts")
    def create_contact():
        payload = request.get_json(silent=True) or {}
        data, errors = clean_contact(payload)
        if errors:
            return jsonify(error="Please fix the highlighted fields.", fields=errors), 400
        if not any(data.get(k) for k in ("name", "company", "mobile", "email")):
            return jsonify(error="Enter at least a name, company, phone number or e-mail."), 400
        if not payload.get("force"):
            dups = db.find_duplicates(data)
            if dups:
                return jsonify(error="duplicate", duplicates=dups), 409
        images = _commit_temp_images(app, payload.get("temp") or {})
        source = payload.get("source") if payload.get("source") in ("ai", "ocr", "manual") else ""
        contact = db.create_contact(data, images, raw_text=str(payload.get("raw_text") or "")[:20000], source=source)
        return jsonify(contact), 201

    @app.put("/api/contacts/<int:cid>")
    def update_contact(cid):
        existing = db.get_contact(cid)
        if not existing:
            return jsonify(error="Contact not found."), 404
        payload = request.get_json(silent=True) or {}
        data, errors = clean_contact(payload)
        if errors:
            return jsonify(error="Please fix the highlighted fields.", fields=errors), 400
        if payload.get("merge"):
            # Merging a new scan into an existing contact: only overwrite with non-empty values,
            # and append notes instead of replacing them.
            data = {k: v for k, v in data.items() if v}
            if data.get("notes") and existing["notes"] and data["notes"] not in existing["notes"]:
                data["notes"] = existing["notes"] + "\n" + data["notes"]
        images = _commit_temp_images(app, payload.get("temp") or {})
        contact = db.update_contact(cid, data, images)
        for side in ("front", "back"):
            old = existing[f"{side}_image"]
            if images.get(side) and old and old != images[side]:
                _remove_upload(app, old)
        return jsonify(contact)

    @app.delete("/api/contacts/<int:cid>")
    def delete_contact(cid):
        c = db.delete_contact(cid)
        if not c:
            return jsonify(error="Contact not found."), 404
        for side in ("front_image", "back_image"):
            if c[side]:
                _remove_upload(app, c[side])
        return jsonify(ok=True)

    @app.post("/api/contacts/bulk-delete")
    def bulk_delete():
        ids = (request.get_json(silent=True) or {}).get("ids") or []
        deleted = 0
        for cid in ids:
            if isinstance(cid, int):
                c = db.delete_contact(cid)
                if c:
                    deleted += 1
                    for side in ("front_image", "back_image"):
                        if c[side]:
                            _remove_upload(app, c[side])
        return jsonify(deleted=deleted)

    # ---------------------------------------------------------------- dashboard
    @app.get("/api/stats")
    def stats():
        return jsonify(db.stats())

    @app.get("/api/filters")
    def filters():
        return jsonify(companies=db.distinct_values("company"), cities=db.distinct_values("city"))

    # ---------------------------------------------------------------- export
    @app.get("/api/export")
    def export():
        fmt = request.args.get("format", "xlsx")
        contacts = db.list_contacts(request.args, paginate=False)["items"]
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        base = request.host_url
        if fmt == "csv":
            return Response(to_csv(contacts, base), mimetype="text/csv",
                            headers={"Content-Disposition": f'attachment; filename="contacts_{stamp}.csv"'})
        data = to_xlsx(contacts, base)
        return send_file(io.BytesIO(data), as_attachment=True, download_name=f"contacts_{stamp}.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    @app.get("/api/backup")
    def backup():
        path = backup_zip(app.config["DATABASE"], app.config["UPLOAD_DIR"])

        @after_this_request
        def _cleanup(resp):
            try:
                os.remove(path)
            except OSError:
                pass
            return resp

        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        return send_file(path, as_attachment=True, download_name=f"card_scanner_backup_{stamp}.zip",
                         mimetype="application/zip")

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify(error="The image is too large (max 25 MB)."), 413

    return app


# -------------------------------------------------------------------- image helpers
def _temp_dir(app: Flask) -> str:
    return os.path.join(app.config["UPLOAD_DIR"], "tmp")


def _temp_path(app: Flask, temp_id: str) -> str | None:
    if not isinstance(temp_id, str) or not TEMP_ID_RE.match(temp_id):
        return None
    return os.path.join(_temp_dir(app), f"{temp_id}.jpg")


def _store_temp_image(app: Flask, raw: bytes) -> str:
    if raw.startswith(b"data:"):
        raw = base64.b64decode(raw.split(b",", 1)[1])
    if not raw:
        raise ValueError("the file is empty.")
    try:
        img = Image.open(io.BytesIO(raw))
        fmt = img.format
        img.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("unsupported or corrupted image. Use JPG, JPEG or PNG.") from exc
    if fmt not in ALLOWED_FORMATS:
        raise ValueError(f"{fmt} is not supported. Use JPG, JPEG or PNG.")
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        img = bg
    else:
        img = img.convert("RGB")
    img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.LANCZOS)
    temp_id = uuid.uuid4().hex
    img.save(_temp_path(app, temp_id), "JPEG", quality=88, optimize=True)  # re-encoding strips EXIF/GPS
    return temp_id


def _commit_temp_images(app: Flask, temp: dict) -> dict:
    out = {}
    for side in ("front", "back"):
        path = _temp_path(app, temp.get(side, ""))
        if path and os.path.exists(path):
            name = f"{uuid.uuid4().hex}.jpg"
            os.replace(path, os.path.join(app.config["UPLOAD_DIR"], name))
            out[side] = name
    return out


def _remove_upload(app: Flask, name: str) -> None:
    if re.fullmatch(r"[0-9a-f]{32}\.jpg", name or ""):
        try:
            os.remove(os.path.join(app.config["UPLOAD_DIR"], name))
        except OSError:
            pass


def _cleanup_temp(app: Flask) -> None:
    cutoff = time.time() - TEMP_TTL_SECONDS
    tdir = _temp_dir(app)
    for name in os.listdir(tdir):
        p = os.path.join(tdir, name)
        try:
            if os.path.getmtime(p) < cutoff:
                os.remove(p)
        except OSError:
            pass
