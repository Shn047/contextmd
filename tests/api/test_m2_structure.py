"""Milestone 2: preserve structure and expose gaps."""

import io
import re
import zipfile

import pytest

from app.core.render import render
from app.parsers.docx import parse_docx
from app.parsers.pdf import parse_pdf


def convert(client, fixtures, name):
    with open(fixtures / name, "rb") as f:
        return client.post("/api/convert", files={"file": (name, f)})


# ── The four-page demo report ──────────────────────────────────────────────

@pytest.fixture
def report(fixtures):
    return parse_pdf(fixtures / "report.pdf", "report.pdf")


def test_every_table_value_appears_exactly_once_in_the_right_row(report, expected):
    exp = expected("report.pdf")
    md = render(report).markdown
    cells = [c.strip() for line in md.splitlines() if line.startswith("|")
             for c in re.split(r"(?<!\\)\|", line)[1:-1]]
    for row in exp["table"]:
        for value in row:
            if value:
                assert cells.count(value.replace("|", "\\|")) == 1, value  # once as a table cell...
                assert len(re.findall(rf"(?<![\w.-]){re.escape(value.replace('|', '\\|'))}(?![\w.])", md)) == 1, value  # ...and nowhere else
        # the label and its values stay on one table line
        line = next(l for l in md.splitlines() if l.startswith(f"| {row[0]} |"))
        assert all(v.replace("|", "\\|") in line for v in row)
    tables = [b for b in report.blocks if b.kind == "table"]
    assert len(tables) == 1 and tables[0].source.page == 2
    assert tables[0].rows == tuple(tuple(r) for r in exp["table"])
    assert tables[0].header_rows == 1 and not tables[0].header_inferred  # bold first row


def test_headings_are_detected_with_paths(report, expected):
    exp = expected("report.pdf")
    headings = [(b.text, b.level, b.source.page) for b in report.blocks if b.kind == "heading"]
    assert headings == [(exp["intro_heading"], 1, 1), (exp["results_heading"], 1, 2), (exp["conclusion_heading"], 1, 4)]
    results_para = next(b for b in report.blocks if getattr(b, "text", "") == exp["results_after"])
    assert results_para.heading_path == ("Results",)


def test_scanned_page_is_flagged_on_its_page_with_a_visible_placeholder(report, expected):
    scans = [w for w in report.warnings if w.code == "POSSIBLE_SCAN"]
    assert [w.location.page for w in scans] == [expected("report.pdf")["scanned_page"]]
    placeholder = next(b for b in report.blocks if b.id == scans[0].block_ids[0])
    assert placeholder.kind == "placeholder" and placeholder.source.page == 3
    assert "[Page 3 requires review — no readable text extracted]" in render(report).markdown
    assert "Weather in week six" not in render(report).markdown  # we never invent the missing text


def test_status_is_never_complete_when_something_is_missing(report):
    result = render(report)
    assert result.status == "needs_review" and result.exportable  # a partial result may be exported, with warnings


def test_running_headers_and_page_numbers_are_kept_but_marked(report, expected):
    exp = expected("report.pdf")
    margins = [b for b in report.blocks if b.region == "margin"]
    assert [b.text for b in margins if b.text == exp["header"]] == [exp["header"]] * 4
    assert [b.text for b in margins if b.text.startswith("Page ")] == exp["footers"]
    assert all(b.heading_path == () for b in margins)  # they belong to no section


def test_block_ids_follow_reading_order(report):
    for page in range(1, 5):
        ids = [b.id for b in report.blocks if b.source.page == page]
        assert ids == sorted(ids)
        tops = [b.source.bbox[1] for b in report.blocks if b.source.page == page]
        assert tops == sorted(tops)


# ── Blank, scanned, mixed, two-column ──────────────────────────────────────

def test_fully_scanned_pdf_cannot_pass_as_a_text_conversion(client, fixtures):
    body = convert(client, fixtures, "scanned.pdf").json()
    codes = [(w["code"], w["location"]["page"]) for w in body["document"]["warnings"]]
    assert ("POSSIBLE_SCAN", 1) in codes and ("POSSIBLE_SCAN", 2) in codes and ("NO_TEXT_RECOVERED", None) in codes
    assert body["render"]["status"] == "no_text"
    assert body["render"]["exportable"] is False and body["render"]["reason"]


def test_blank_scanned_and_mixed_have_distinct_outcomes(fixtures):
    blank = parse_pdf(fixtures / "blank.pdf", "b")
    scanned = parse_pdf(fixtures / "scanned.pdf", "s")
    mixed = parse_pdf(fixtures / "mixed.pdf", "m")
    assert {w.code for w in blank.warnings} == {"BLANK_PAGE", "NO_TEXT_RECOVERED"}
    assert "BLANK_PAGE" not in {w.code for w in scanned.warnings}
    assert {w.code for w in mixed.warnings} == {"IMAGES_NOT_EXTRACTED"}
    assert render(mixed).status == "needs_review"


def test_two_column_page_is_flagged_and_single_column_is_not(fixtures):
    assert [w.code for w in parse_pdf(fixtures / "two-column.pdf", "t").warnings] == ["MULTI_COLUMN"]
    for clean in ["simple.pdf", "report.pdf", "mixed.pdf"]:
        assert "MULTI_COLUMN" not in {w.code for w in parse_pdf(fixtures / clean, clean).warnings}


def test_simple_pdf_has_no_issues_detected(fixtures):
    assert render(parse_pdf(fixtures / "simple.pdf", "s")).status == "no_issues_detected"


# ── Word documents ─────────────────────────────────────────────────────────

@pytest.fixture
def basic(fixtures):
    return parse_docx(fixtures / "basic.docx", "basic.docx")


def test_docx_paragraph_table_paragraph_order_survives(basic, expected):
    exp = expected("basic.docx")
    kinds = [(b.kind, getattr(b, "text", None)) for b in basic.blocks[:4]]
    assert kinds == [("heading", exp["heading"]), ("paragraph", exp["before"]), ("table", None), ("paragraph", exp["after"])]
    assert basic.blocks[2].rows == tuple(tuple(r) for r in exp["table"])
    assert [b.source.element for b in basic.blocks] == sorted(b.source.element for b in basic.blocks)


def test_docx_lists_links_unicode_and_literal_numbers(basic, expected):
    exp = expected("basic.docx")
    lists = [(b.text, b.ordered) for b in basic.blocks if b.kind == "list_item"]
    assert lists == [(t, False) for t in exp["bullets"]] + [(t, True) for t in exp["numbered"]]
    md = render(basic).markdown
    assert exp["link_sentence"] in md          # visible hyperlink text is kept
    assert exp["unicode"] in md                # Thai and Chinese survive
    assert "1\\. This sentence starts" in md  # not turned into a list
    assert "- Second bullet point\n\n1. First numbered step" in md  # two lists stay separate
    assert basic.page_count is None and all(b.source.kind == "docx" for b in basic.blocks)


def test_docx_hard_features_are_warned_and_values_kept_once(fixtures, expected):
    exp = expected("hard.docx")
    doc = parse_docx(fixtures / "hard.docx", "hard.docx")
    codes = {w.code for w in doc.warnings}
    assert {"MERGED_CELLS", "NESTED_TABLE", "TRACKED_CHANGES", "IMAGES_NOT_EXTRACTED"} <= codes
    md = render(doc).markdown
    assert md.count(exp["merged"]) == 1
    assert all(md.count(v) == 1 for v in exp["nested"])
    assert render(doc).status == "needs_review"
    assert "Before the insertion. \n" not in md  # no trailing space that Markdown would read as a line break
    assert md.count(exp["inserted"]) == 1  # tracked insertion read as accepted (D27)
    assert exp["deleted"] not in md  # tracked deletion left out


# ── Formats and archive safety ─────────────────────────────────────────────

@pytest.mark.parametrize("name, status, code", [
    ("legacy.doc", 415, "LEGACY_DOC"),
    ("encrypted.docx", 422, "DOCX_ENCRYPTED"),
])
def test_word_formats_we_cannot_read_are_explained(client, fixtures, name, status, code):
    r = convert(client, fixtures, name)
    assert r.status_code == status and r.json()["error"]["code"] == code
    if code == "LEGACY_DOC":
        assert "Save As" in r.json()["error"]["action"]


def _zip(entries: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_zip_that_is_not_a_word_document(client):
    r = client.post("/api/convert", files={"file": ("x.docx", _zip({"hello.txt": "hi"}))})
    assert r.status_code == 415 and r.json()["error"]["code"] == "UNSUPPORTED_FORMAT"


def test_unsafe_archive_path_is_rejected(client):
    data = _zip({"[Content_Types].xml": "<x/>", "word/document.xml": "<x/>", "../../evil.txt": "x"})
    r = client.post("/api/convert", files={"file": ("x.docx", data)})
    assert r.status_code == 422 and r.json()["error"]["code"] == "DOCX_MALFORMED"


def test_archive_that_expands_too_much_is_rejected_before_parsing(client, monkeypatch):
    import app.core.detect as detect
    monkeypatch.setattr(detect, "MAX_DOCX_EXPANDED", 10_000)
    data = _zip({"[Content_Types].xml": "<x/>", "word/document.xml": "<x/>" + " " * 50_000})  # compresses to ~100 bytes
    assert len(data) < 2_000
    r = client.post("/api/convert", files={"file": ("bomb.docx", data)})
    assert r.status_code == 413 and r.json()["error"]["code"] == "DOCX_TOO_LARGE"


def test_word_upload_end_to_end(client, fixtures, expected):
    body = convert(client, fixtures, "basic.docx").json()
    assert body["document"]["format"] == "docx" and body["render"]["status"] == "no_issues_detected"
    assert re.search(r"^\| River \| 12 \| -0\.5 \|$", body["render"]["markdown"], re.M)
