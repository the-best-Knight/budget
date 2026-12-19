"""Reading a myPay LES. Every LES here is made up (tests/les_fake.py); a real one never goes in the repo.
The big one: no name, SSN or address from the file reaches a response, the database or a log."""
import base64
import logging
import re

import pytest

from app import db, les
from conftest import PASSWORD
from les_fake import SAMPLE_LINES, make_pdf

SSN_SHAPED = re.compile(r"(?<!\d)\d{3}-?\d{2}-?\d{4}(?!\d)")
FAKE_SSN, FAKE_NAME, FAKE_STREET = "123-45-6789", "DOE JANE X", "1200 MAPLE ST"
WITH_IDENTITY = [
    "ID NAME (LAST, FIRST, MI) SOC. SEC. NO. GRADE PAY DATE YRS SVC ETS BRANCH ADSN/DSSN PERIOD COVERED",
    f"{FAKE_NAME} {FAKE_SSN} E4 210601 04 281130 NAVY 1234 1-30 NOV 26",
    "MAILING ADDRESS",
    FAKE_STREET,
    "SPRINGFIELD ST 00000",
] + SAMPLE_LINES[3:] + ["REMARKS: REF 987654321 AND 987-65-4321 ON FILE"]


def _b64(lines):
    return base64.b64encode(make_pdf(lines)).decode()


@pytest.fixture(autouse=True)
def _fresh_limit():
    les._reads.clear()
    yield
    les._reads.clear()


def test_the_sample_reads_right():
    r = les.read(les.SAMPLE.read_bytes())
    assert r["period"] == "2026-12"
    assert (r["base_pay"], r["bah"], r["bas"], r["other_entitlements"]) == (385020, 181200, 46577, 15000)
    assert r["taxes"] == {"federal": 28540, "social_security": 23871, "medicare": 5583, "state": 0}
    assert (r["tsp_pct"], r["roth_pct"], r["tsp_amount"]) == (500, 300, 30802)
    assert (r["allotments"], r["mid_month"], r["eom"], r["take_home"]) == (20000, 250000, 265851, 515851)
    assert r["missing"] == []


def test_the_bundled_sample_is_the_made_up_one():
    assert les.SAMPLE.read_bytes() == make_pdf(SAMPLE_LINES)


def test_identity_lines_come_out_first():
    lines = les.strip_identity(les.pdf_text(make_pdf(WITH_IDENTITY)))
    text = "\n".join(lines)
    assert FAKE_NAME not in text and FAKE_STREET not in text and "SPRINGFIELD" not in text
    assert not SSN_SHAPED.search(text)
    assert "1-30 NOV 26" in lines   # the pay period stays
    assert any(x.startswith("BAS 465.77 FICA-SOC SECURITY") for x in lines)   # "SOC SECURITY" tax isn't identity


def test_nothing_from_the_file_reaches_the_response_the_database_or_the_logs(client, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    before = _db_text()
    r = client.post("/api/les/read", json={"pdf": _b64(WITH_IDENTITY)})
    assert r.status_code == 200, r.text
    assert r.json()["period"] == "2026-11" and r.json()["base_pay"] == 385020
    bad = client.post("/api/les/read", json={"pdf": base64.b64encode(b"%PDF-1.4 " + FAKE_SSN.encode() + b" junk").decode()})
    assert bad.status_code == 422
    logs = caplog.text + "".join(capsys.readouterr())
    assert "pypdf" not in caplog.text   # the PDF library says nothing, so it can't quote the file
    after = _db_text()
    for where in (r.text, bad.text, logs):
        assert FAKE_NAME not in where and FAKE_STREET not in where and not SSN_SHAPED.search(where)
    assert after == before   # reading saves nothing, so nothing from the file can be in the database
    assert "123456789" not in after.replace("-", "") and "987654321" not in after


def _db_text():
    conn = db.connect()
    try:
        tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return "\n".join(repr(tuple(row)) for t in tables for row in conn.execute(f"SELECT * FROM {t}").fetchall()
                         if t not in ("sessions", "login_events"))
    finally:
        conn.close()


@pytest.mark.parametrize("pdf,status", [
    (base64.b64encode(b"Date,Amount\n1,2\n").decode(), 422),   # not a PDF
    (base64.b64encode(b"%PDF-1.4 not really").decode(), 422),   # a broken PDF
    ("not base64!!", 422),
    (base64.b64encode(b"%PDF-" + b"0" * (les.MAX_PDF + 1)).decode(), 422),   # too big
])
def test_bad_files_get_a_plain_422(client, pdf, status):
    r = client.post("/api/les/read", json={"pdf": pdf})
    assert r.status_code == status
    assert "Traceback" not in r.text and "PdfReadError" not in r.text and "not really" not in r.text


def test_reading_is_rate_limited(client):
    for _ in range(les.READS_PER_WINDOW):
        assert client.post("/api/les/read", json={"sample": True}).status_code == 200
    assert client.post("/api/les/read", json={"sample": True}).status_code == 429


def test_view_only_cant_read_one(client):
    client.post("/api/admin/users", json={"username": "looker", "password": PASSWORD, "household": "Home", "is_admin": False})
    uid = next(u["id"] for u in client.get("/api/admin/users").json()["users"] if u["username"] == "looker")
    client.put(f"/api/admin/users/{uid}/role", json={"role": "viewer"})
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "looker", "password": PASSWORD})
    assert client.post("/api/les/read", json={"sample": True}).status_code == 403


def test_the_demo_reads_only_the_sample(monkeypatch, client):
    from app import demo
    monkeypatch.setattr(demo, "ON", True)
    assert client.post("/api/les/read", json={"pdf": _b64(SAMPLE_LINES)}).status_code == 403
    r = client.post("/api/les/read", json={"sample": True})
    assert r.status_code == 200 and r.json()["sample"] is True


def test_the_page_has_no_html_sinks_for_it():
    from pathlib import Path
    js = (Path(__file__).parent.parent / "app" / "static" / "js" / "09b-les.js").read_text()
    assert "innerHTML" not in js and "insertAdjacentHTML" not in js and "/api/les/read" in js
