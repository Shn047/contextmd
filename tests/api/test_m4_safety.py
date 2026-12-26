"""Milestone 4: limits, isolation, request guards, recovery and offline operation."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app.core import isolation
from app.core.render import render
from app.parsers.pdf import parse_pdf

REPO = Path(__file__).resolve().parents[2]


def _temp_dirs() -> set[str]:
    return {p.name for p in Path(tempfile.gettempdir()).glob("contextmd-*")}


def _upload(client, name, data):
    return client.post("/api/convert", files={"file": (name, data)})


# ── Two-column reading order (D26) ─────────────────────────────────────────

@pytest.mark.parametrize("name", ["two-column.pdf", "two-column-aligned.pdf"])
def test_two_columns_are_read_left_then_right_and_flagged(fixtures, expected, name):
    doc = parse_pdf(fixtures / name, name)
    text = " ".join(render(doc).markdown.split())
    positions = [text.find(s) for s in expected(name)["sentences"]]
    assert min(positions) >= 0, "a sentence was broken"
    assert positions == sorted(positions), "sentences out of order"
    assert [w.code for w in doc.warnings] == ["MULTI_COLUMN"]


@pytest.mark.parametrize("name", ["simple.pdf", "report.pdf", "mixed.pdf", "repeated-body.pdf"])
def test_single_column_pages_are_not_flagged(fixtures, name):
    assert "MULTI_COLUMN" not in {w.code for w in parse_pdf(fixtures / name, name).warnings}


# ── Isolation and limits ───────────────────────────────────────────────────

def test_parse_timeout_stops_the_worker_cleans_up_and_recovers(client, fixtures, monkeypatch):
    import time

    before = _temp_dirs()
    monkeypatch.setattr(isolation, "PARSE_TIMEOUT_S", 0.5)  # long.pdf needs several seconds
    started = time.perf_counter()
    r = _upload(client, "long.pdf", (fixtures / "long.pdf").read_bytes())
    elapsed = time.perf_counter() - started
    assert r.status_code == 504 and r.json()["error"]["code"] == "PARSE_TIMEOUT"
    assert elapsed < 2.0, f"answered after {elapsed:.1f} s: the worker was waited for, not stopped"
    assert isolation._spawn.active_children() == []  # the worker was stopped, not left running
    assert _temp_dirs() == before
    monkeypatch.setattr(isolation, "PARSE_TIMEOUT_S", 60)
    assert _upload(client, "simple.pdf", (fixtures / "simple.pdf").read_bytes()).status_code == 200


def test_page_limit_is_checked_before_reading_pages(client, fixtures, monkeypatch):
    monkeypatch.setenv("CONTEXTMD_MAX_PAGES", "3")  # read by the fresh parse process
    r = _upload(client, "report.pdf", (fixtures / "report.pdf").read_bytes())
    assert r.status_code == 413 and r.json()["error"]["code"] == "TOO_MANY_PAGES"
    assert "4 pages" in r.json()["error"]["message"]


def test_unexpected_parser_failure_reports_no_details(tmp_path):
    receive, send = isolation._spawn.Pipe(duplex=False)
    isolation._child(send, "pdf", str(tmp_path), "folder.pdf")  # a folder, not a file: an unexpected error
    kind, (status, code, message, _action) = receive.recv()
    assert (kind, status, code) == ("error", 422, "PARSE_FAILED") and str(tmp_path) not in message


# ── Bad inputs: helpful error, no stack trace, no leftovers, next upload works ─

def _bad_inputs(fixtures):
    return [
        ("broken.pdf", b"%PDF-1.7\n this is not really a pdf", 422, "PDF_MALFORMED"),
        ("encrypted.pdf", (fixtures / "encrypted.pdf").read_bytes(), 422, "PDF_ENCRYPTED"),
        ("legacy.doc", (fixtures / "legacy.doc").read_bytes(), 415, "LEGACY_DOC"),
        ("encrypted.docx", (fixtures / "encrypted.docx").read_bytes(), 422, "DOCX_ENCRYPTED"),
        ("photo.pdf", b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, 415, "UNSUPPORTED_FORMAT"),  # disguised
        ("broken.docx", b"PK\x03\x04 truncated", 422, "DOCX_MALFORMED"),
    ]


def test_bad_inputs_recover_without_leftovers(client, fixtures):
    before = _temp_dirs()
    for name, data, status, code in _bad_inputs(fixtures):
        r = _upload(client, name, data)
        body = r.text
        assert r.status_code == status and r.json()["error"]["code"] == code, name
        assert "Traceback" not in body and "File \"" not in body
        assert r.json()["error"]["action"]
        assert _upload(client, "simple.pdf", (fixtures / "simple.pdf").read_bytes()).status_code == 200
    assert _temp_dirs() == before


# ── Request guard ──────────────────────────────────────────────────────────

def test_requests_for_other_host_names_are_refused(fixtures):
    from fastapi.testclient import TestClient

    from app.main import app

    r = TestClient(app, base_url="http://attacker.example").get("/api/health")
    assert r.status_code == 400 and r.json()["error"]["code"] == "HOST_NOT_ALLOWED"


def test_other_websites_cannot_post_files(client, fixtures):
    data = (fixtures / "simple.pdf").read_bytes()
    r = client.post("/api/convert", files={"file": ("s.pdf", data)}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"
    ok = client.post("/api/convert", files={"file": ("s.pdf", data)}, headers={"Origin": "http://127.0.0.1:5173"})
    assert ok.status_code == 200


def test_declared_size_is_refused_before_reading(client, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 1000)
    r = client.post("/api/convert", content=b"x" * 10, headers={"Content-Length": "999999999",
                                                                "Content-Type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"


def test_streamed_size_without_length_is_counted(client, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "MAX_RENDER_REQUEST_BYTES", 2000)

    def chunks():  # no Content-Length: the body arrives in pieces
        yield b'{"document": "'
        for _ in range(100):
            yield b"a" * 100
        yield b'"}'

    r = client.post("/api/render", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["error"]["code"] == "REQUEST_TOO_LARGE"


def test_output_size_limit(client, fixtures, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "MAX_OUTPUT_BYTES", 100)
    r = _upload(client, "simple.pdf", (fixtures / "simple.pdf").read_bytes())
    assert r.status_code == 413 and r.json()["error"]["code"] == "OUTPUT_TOO_LARGE"


# ── Edge cases in counting ─────────────────────────────────────────────────

def test_empty_document_has_no_division_by_zero(fixtures):
    r = render(parse_pdf(fixtures / "blank.pdf", "b"))
    assert r.tokens.reduction_percent is None and r.markdown == "" and not r.exportable


# ── Offline: every fixture converts with all non-loopback network access blocked ─

OFFLINE_SCRIPT = r"""
import json, socket, sys
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app, base_url="http://127.0.0.1")
results = {}
for f in sorted(Path(sys.argv[1]).iterdir()):
    if f.name.endswith(".json"):
        continue
    r = client.post("/api/convert", files={"file": (f.name, f.read_bytes())})
    results[f.name] = r.status_code
    if r.status_code == 200:
        body = r.json()
        again = client.post("/api/render", json={"document": body["document"],
                                                 "approved_cleanup": [s["id"] for s in body["render"]["suggestions"]]})
        results[f.name + " render"] = again.status_code
try:
    socket.create_connection(("93.184.216.34", 80), timeout=2)
    results["guard"] = "NOT BLOCKED"
except PermissionError:
    results["guard"] = "blocked"
try:
    socket.getaddrinfo("example.com", 443)
    results["dns"] = "NOT BLOCKED"
except PermissionError:
    results["dns"] = "blocked"
print(json.dumps(results))
"""


def test_everything_works_with_the_network_blocked(fixtures):
    env = {**os.environ, "CONTEXTMD_BLOCK_NETWORK": "1", "PYTHONPATH": f"{REPO / 'apps/api'}{os.pathsep}{REPO}"}
    out = subprocess.run([sys.executable, "-c", OFFLINE_SCRIPT, str(fixtures)], env=env, capture_output=True,
                         text=True, timeout=300, cwd=REPO)
    assert out.returncode == 0, out.stderr[-2000:]
    results = json.loads(out.stdout.strip().splitlines()[-1])
    assert results.pop("guard") == "blocked" and results.pop("dns") == "blocked"
    expected_failures = {"encrypted.pdf", "legacy.doc", "encrypted.docx"}
    for name, status in results.items():
        if name.split(" ")[0] in expected_failures:
            assert status in (413, 415, 422), name
        else:
            assert status == 200, f"{name}: {status}"
    assert "network blocked" not in out.stderr
