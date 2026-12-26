"""Milestone 1: one PDF, end to end through the HTTP API."""

import os
import tempfile

import pytest

from app.core.model import Document
from app.parsers.pdf import parse_pdf


def test_simple_pdf_paragraphs_come_back_exactly(fixtures, expected):
    doc = parse_pdf(fixtures / "simple.pdf", "simple.pdf")
    assert [b.text for b in doc.blocks] == expected("simple.pdf")["paragraphs"]
    assert doc.page_count == 1
    assert [b.id for b in doc.blocks] == ["p001-b001", "p001-b002", "p001-b003", "p001-b004"]
    assert all(b.source.page == 1 and b.region == "body" for b in doc.blocks)


def test_block_ids_are_stable_for_the_same_file(fixtures):
    a = parse_pdf(fixtures / "simple.pdf", "simple.pdf")
    b = parse_pdf(fixtures / "simple.pdf", "simple.pdf")
    assert a == b


def test_bounding_boxes_are_top_left_page_points(fixtures):
    first, second = parse_pdf(fixtures / "simple.pdf", "simple.pdf").blocks[:2]
    x0, top, x1, bottom = first.source.bbox
    assert 0 <= x0 < x1 <= 595.3 and 0 <= top < bottom <= 841.9  # inside an A4 page
    assert second.source.bbox[1] > first.source.bbox[1]  # later text is lower on the page


def test_convert_returns_document_and_markdown(client, fixtures, expected):
    with open(fixtures / "simple.pdf", "rb") as f:
        r = client.post("/api/convert", files={"file": ("simple.pdf", f, "application/pdf")})
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    Document.model_validate(body["document"])  # the response is a valid document
    assert "Sentinel sentence: the quick brown fox counts 42 hives." in body["render"]["markdown"]
    assert body["render"]["markdown"].endswith("hives.\n")
    assert body["render"]["counts"]["utf8_bytes"] == len(body["render"]["markdown"].encode("utf-8"))


def test_render_rebuilds_from_blocks_and_reset_is_exact(client, fixtures):
    with open(fixtures / "simple.pdf", "rb") as f:
        converted = client.post("/api/convert", files={"file": ("simple.pdf", f)}).json()
    doc, original = converted["document"], converted["render"]["markdown"]
    fewer = client.post("/api/render", json={"document": doc, "excluded": ["p001-b004"]}).json()  # one paragraph
    assert "Sentinel sentence" not in fewer["markdown"] and fewer["counts"]["blocks_included"] == 3
    reset = client.post("/api/render", json={"document": doc, "excluded": []}).json()
    assert reset["markdown"] == original  # byte-identical


@pytest.mark.parametrize("payload_change, where", [
    ({"excluded": ["p009-b999"]}, "excluded IDs not in the document"),
    ({"excluded": ["p001-b001", "p001-b001"]}, "unique"),
    ({"unexpected": True}, "unexpected"),
])
def test_render_rejects_bad_references(client, fixtures, payload_change, where):
    with open(fixtures / "simple.pdf", "rb") as f:
        doc = client.post("/api/convert", files={"file": ("simple.pdf", f)}).json()["document"]
    r = client.post("/api/render", json={"document": doc, **payload_change})
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_REQUEST"


def test_render_rejects_a_tampered_document(client, fixtures):
    with open(fixtures / "simple.pdf", "rb") as f:
        doc = client.post("/api/convert", files={"file": ("simple.pdf", f)}).json()["document"]
    doc["blocks"][1]["id"] = doc["blocks"][0]["id"]  # duplicate ID
    assert client.post("/api/render", json={"document": doc}).status_code == 422


@pytest.mark.parametrize("name, data, status, code", [
    ("notes.txt", b"just text", 415, "UNSUPPORTED_FORMAT"),
    ("fake.pdf", b"PK\x03\x04 a zip pretending", 422, "DOCX_MALFORMED"),  # content decides, not the extension
    ("empty.pdf", b"", 422, "FILE_EMPTY"),
    ("broken.pdf", b"%PDF-1.7\n this is not really a pdf", 422, "PDF_MALFORMED"),
])
def test_bad_inputs_get_a_helpful_error_and_no_stack_trace(client, name, data, status, code):
    r = client.post("/api/convert", files={"file": (name, data)})
    assert r.status_code == status
    err = r.json()["error"]
    assert err["code"] == code and err["message"] and err["action"]
    assert "Traceback" not in r.text


def test_oversized_upload_is_rejected_by_counting_real_bytes(client, monkeypatch):
    import app.main
    monkeypatch.setattr(app.main, "MAX_UPLOAD_BYTES", 1000)
    r = client.post("/api/convert", files={"file": ("big.pdf", b"%PDF-" + b"x" * 2000)})
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_no_temporary_files_are_left_behind(client, fixtures):
    def ours():
        return {n for n in os.listdir(tempfile.gettempdir()) if n.startswith("contextmd-")}
    before = ours()
    with open(fixtures / "simple.pdf", "rb") as f:
        client.post("/api/convert", files={"file": ("simple.pdf", f)})
    client.post("/api/convert", files={"file": ("broken.pdf", b"%PDF-1.7 broken")})
    assert ours() == before


def test_display_name_is_made_safe():
    from app.main import safe_display_name
    assert safe_display_name("../../etc/passwd") == "passwd"
    assert safe_display_name("re\x00port\n.pdf") == "report.pdf"
    assert safe_display_name("") == "document"


def test_password_protected_pdf_is_explained(client, fixtures):
    with open(fixtures / "encrypted.pdf", "rb") as f:
        r = client.post("/api/convert", files={"file": ("locked.pdf", f)})
    assert r.status_code == 422 and r.json()["error"]["code"] == "PDF_ENCRYPTED"
