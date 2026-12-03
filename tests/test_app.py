import io
import zipfile

import pytest
from openpyxl import load_workbook
from PIL import Image

from cardscanner import create_app
from cardscanner.card_parser import parse_card_text

SAMPLE_CARD = """RAJESH KUMAR SHARMA
Senior Sales Manager
Paras Telecom Pvt. Ltd.
Mob: +91 98200 12345 / 98201 54321
Tel: 022-2765 4321
Fax: 022 2765 4322
Email: rajesh.sharma @ parastelecom .com
www.parastelecom.com
Plot No. 12, Sector 5, MIDC Industrial Area,
Navi Mumbai - 400710, Maharashtra, India
"""


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    app = create_app({"TESTING": True})
    return app.test_client()


def _jpeg(color=(240, 240, 240)):
    buf = io.BytesIO()
    Image.new("RGB", (700, 400), color).save(buf, "JPEG")
    buf.seek(0)
    return buf


# ------------------------------------------------------------------ parser
def test_parser_indian_card():
    r = parse_card_text(SAMPLE_CARD)
    assert r["name"] == "RAJESH KUMAR SHARMA"
    assert r["designation"] == "Senior Sales Manager"
    assert r["company"].startswith("Paras Telecom Pvt")
    assert r["email"] == "rajesh.sharma@parastelecom.com"
    assert r["website"] == "www.parastelecom.com"
    assert r["mobile"].endswith("9820012345")
    assert r["alt_mobile"].endswith("9820154321")
    assert r["city"] == "Navi Mumbai"
    assert r["state"] == "Maharashtra"
    assert r["country"] == "India"
    assert "Fax" in r["other_info"]


def test_parser_us_card_with_linkedin():
    r = parse_card_text("Jane Doe\nChief Technology Officer\nACME ROBOTICS\njane@acmerobotics.io\n"
                        "+1 (415) 555-0199\nlinkedin.com/in/janedoe\n500 Market Street, Suite 200\n"
                        "San Francisco, California 94105")
    assert r["name"] == "Jane Doe"
    assert r["designation"] == "Chief Technology Officer"
    assert r["company"] == "ACME ROBOTICS"
    assert r["linkedin"] == "https://linkedin.com/in/janedoe"
    assert r["city"] == "San Francisco" and r["state"] == "California" and r["country"] == "USA"


def test_parser_leaves_missing_fields_blank():
    r = parse_card_text("Priya Nair\npriya.nair@gmail.com\n9876543210")
    assert r["name"] == "Priya Nair"
    assert r["company"] == "" and r["designation"] == "" and r["address"] == "" and r["country"] == ""


def test_parser_empty():
    assert all(v == "" for v in parse_card_text("").values())


# ------------------------------------------------------------------ API
def test_full_scan_save_flow(client):
    res = client.post("/api/scan", data={"front": (_jpeg(), "front.jpg"), "back": (_jpeg(), "back.jpg")},
                      content_type="multipart/form-data")
    assert res.status_code == 200
    temp = res.get_json()["temp"]
    assert set(temp) == {"front", "back"}
    assert res.get_json()["fields"] is None  # no AI key -> client does OCR

    fields = client.post("/api/parse", json={"text": SAMPLE_CARD}).get_json()["fields"]
    res = client.post("/api/contacts", json={**fields, "temp": temp, "raw_text": SAMPLE_CARD, "source": "ocr"})
    assert res.status_code == 201, res.get_json()
    c = res.get_json()
    assert c["contact_code"] == "BC-00001"
    assert c["front_image_url"] and c["back_image_url"]
    assert client.get(c["front_image_url"]).status_code == 200

    # persists across requests (new app instance on same DB would see it too)
    assert client.get("/api/contacts").get_json()["total"] == 1
    stats = client.get("/api/stats").get_json()
    assert stats["total_scanned"] == 1 and stats["total_companies"] == 1


def test_rejects_non_image(client):
    res = client.post("/api/scan", data={"front": (io.BytesIO(b"not an image"), "x.jpg")},
                      content_type="multipart/form-data")
    assert res.status_code == 400


def test_validation(client):
    res = client.post("/api/contacts", json={"name": "A", "email": "bad@", "mobile": "12"})
    assert res.status_code == 400
    assert set(res.get_json()["fields"]) == {"email", "mobile"}
    assert client.post("/api/contacts", json={"notes": "only notes"}).status_code == 400


def test_duplicate_detection_and_merge(client):
    a = client.post("/api/contacts", json={"name": "Amit", "mobile": "+91 98765 43210", "email": "amit@x.com"}).get_json()
    # same phone in a different format
    res = client.post("/api/contacts", json={"name": "Amit S", "mobile": "098765-43210"})
    assert res.status_code == 409
    dups = res.get_json()["duplicates"]
    assert dups[0]["id"] == a["id"] and dups[0]["match_on"] == ["phone"]
    # same email, different case
    res = client.post("/api/contacts", json={"name": "X", "email": "AMIT@X.COM"})
    assert res.status_code == 409
    # save as separate
    assert client.post("/api/contacts", json={"name": "Amit S", "mobile": "098765-43210", "force": True}).status_code == 201
    # merge into existing: blank fields don't overwrite
    merged = client.put(f"/api/contacts/{a['id']}", json={"name": "", "designation": "CEO", "merge": True}).get_json()
    assert merged["name"] == "Amit" and merged["designation"] == "CEO"


def test_search_filter_sort(client):
    for name, comp, city, mob in [("Zara", "Beta Ltd", "Pune", "9000000001"),
                                  ("Arun", "Alpha Pvt Ltd", "Delhi", "9000000002"),
                                  ("Meera", "Alpha Pvt Ltd", "Pune", "9000000003")]:
        client.post("/api/contacts", json={"name": name, "company": comp, "city": city, "mobile": mob})
    q = lambda **kw: client.get("/api/contacts", query_string=kw).get_json()
    assert q(q="alpha")["total"] == 2
    assert q(q="90000 00003")["items"][0]["name"] == "Meera"  # phone search ignores formatting
    assert q(company="alpha pvt ltd")["total"] == 2
    assert q(city="Pune")["total"] == 2
    assert [c["name"] for c in q(sort="name", order="asc")["items"]] == ["Arun", "Meera", "Zara"]
    assert q(date_from="2000-01-01", date_to="2999-01-01")["total"] == 3
    assert q(date_from="2999-01-01")["total"] == 0
    assert client.get("/api/filters").get_json()["companies"] == ["Alpha Pvt Ltd", "Beta Ltd"]


def test_edit_and_delete(client):
    img = client.post("/api/scan", data={"front": (_jpeg(), "f.png")}, content_type="multipart/form-data").get_json()["temp"]
    c = client.post("/api/contacts", json={"name": "Old", "temp": img}).get_json()
    up = client.put(f"/api/contacts/{c['id']}", json={"name": "New", "notes": "Met at expo"}).get_json()
    assert up["name"] == "New" and up["notes"] == "Met at expo"
    assert client.delete(f"/api/contacts/{c['id']}").status_code == 200
    assert client.get(c["front_image_url"]).status_code == 404
    assert client.get(f"/api/contacts/{c['id']}").status_code == 404


def test_exports(client):
    ids = [client.post("/api/contacts", json={"name": n, "mobile": m, "company": "Co Ltd"}).get_json()["id"]
           for n, m in [("Ann", "9811111111"), ("Bob", "9822222222")]]
    res = client.get("/api/export?format=xlsx")
    assert res.status_code == 200
    wb = load_workbook(io.BytesIO(res.data))
    ws = wb["Contacts"]
    header = [c.value for c in ws[1]]
    assert header[:4] == ["Contact ID", "Person Name", "Designation", "Company Name"]
    assert ws.max_row == 3
    assert ws.cell(row=2, column=5).value in ("9811111111", "9822222222")  # phone stored as text

    sel = client.get(f"/api/export?format=xlsx&ids={ids[0]}")
    assert load_workbook(io.BytesIO(sel.data))["Contacts"].max_row == 2

    csv = client.get(f"/api/export?format=csv&ids={ids[1]}").data.decode("utf-8-sig")
    assert "Bob" in csv and "Ann" not in csv

    backup = client.get("/api/backup")
    assert "contacts.db" in zipfile.ZipFile(io.BytesIO(backup.data)).namelist()


def test_path_traversal_blocked(client):
    assert client.get("/uploads/../contacts.db").status_code == 404
    assert client.get("/api/temp-image/..%2F..%2Fcontacts").status_code == 404
