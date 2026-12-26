"""Milestone 3: reversible cleanup, section selection and token accounting."""

import itertools

import pytest

from app.core import tokens
from app.core.cleanup import comparison_key, suggest
from app.core.render import render
from app.parsers.docx import parse_docx
from app.parsers.pdf import parse_pdf

needs_tokenizer = pytest.mark.skipif(not tokens.available(), reason="run `make tokenizer` first")


@pytest.fixture
def report(fixtures):
    return parse_pdf(fixtures / "report.pdf", "report.pdf")


def _id(doc, text):
    return next(b.id for b in doc.blocks if getattr(b, "text", None) == text)


# ── Cleanup suggestions ────────────────────────────────────────────────────

def test_demo_suggests_exactly_the_four_running_headers(report, expected):
    exp = expected("report.pdf")
    by_text = {s.text: s for s in suggest(report)}
    header = by_text[exp["header"]]
    assert header.position == "top" and header.pages == (1, 2, 3, 4) and len(header.block_ids) == 4
    footer = next(s for s in suggest(report) if s.position == "bottom")
    assert footer.pages == (1, 2, 3, 4)  # "Page 1".."Page 4" grouped as one page counter


def test_cleanup_keeps_the_results_and_the_scan_marker(report, expected):
    exp = expected("report.pdf")
    md = render(report, approved_cleanup=[s.id for s in suggest(report)]).markdown
    assert exp["header"] not in md and "Page 2\n" not in md
    for row in exp["table"]:
        assert row[0] in md
    assert "[Page 3 requires review" in md


def test_repeated_body_sentence_survives_every_cleanup(fixtures, expected):
    exp = expected("repeated-body.pdf")
    doc = parse_pdf(fixtures / "repeated-body.pdf", "x")
    suggestions = suggest(doc)
    assert [s.text for s in suggestions] == [exp["header"]]
    md = render(doc, approved_cleanup=[s.id for s in suggestions]).markdown
    assert md.count(exp["sentence"]) == 4 and exp["header"] not in md


def test_no_suggestions_below_three_pages_or_for_word(fixtures):
    assert suggest(parse_pdf(fixtures / "simple.pdf", "s")) == []
    assert suggest(parse_docx(fixtures / "basic.docx", "b")) == []


@pytest.mark.parametrize("text, key", [
    ("Page 3", "page #"), ("3", "#"), ("3 of 12", "# of #"), ("- 3 -", "- # -"), ("Page 3 / 4", "page # / #"),
    ("Rooftop  study", "Rooftop study"),          # whitespace only
    ("Results for 2026", "Results for 2026"),    # numbers in ordinary text are kept
])
def test_comparison_key_only_normalises_standalone_counters(text, key):
    assert comparison_key(text) == key


# ── Section selection ──────────────────────────────────────────────────────

def test_excluding_a_heading_leaves_out_its_section_but_not_margins(report, expected):
    exp = expected("report.pdf")
    r = render(report, excluded=[_id(report, exp["intro_heading"])])
    assert exp["intro"][0] not in r.markdown and exp["results_heading"] in r.markdown
    assert r.markdown.count(exp["header"]) == 4  # page headers are cleanup's job, not the section's


def test_repeated_heading_names_are_told_apart_by_id(fixtures, expected):
    exp = expected("sections.docx")
    doc = parse_docx(fixtures / "sections.docx", "s")
    second = [b.id for b in doc.blocks if getattr(b, "text", None) == "Method"][1]
    md = render(doc, excluded=[second]).markdown
    assert exp["sections"][0][1] in md          # first "Method" kept
    assert exp["sections"][1][1] not in md      # second "Method" gone, with its table
    assert md.count("## Method") == 1 and "| North | 6 |" not in md


def test_excluding_a_page(report, expected):
    r = render(report, excluded_pages=[2])
    assert "0.87" not in r.markdown and expected("report.pdf")["conclusion"] in r.markdown


def test_choices_are_order_independent_and_reset_is_byte_identical(report, expected):
    exp = expected("report.pdf")
    original = render(report).markdown
    choices = [("excluded", [_id(report, exp["intro_heading"])]), ("excluded_pages", [4]),
               ("approved_cleanup", [s.id for s in suggest(report)])]
    results = set()
    for order in itertools.permutations(choices):
        kwargs = {}
        for name, value in order:   # apply one by one, like clicks
            kwargs[name] = value
            render(report, **kwargs)
        results.add(render(report, **kwargs).markdown)
    assert len(results) == 1
    assert render(report).markdown == original


def test_everything_excluded_disables_export(report):
    r = render(report, excluded_pages=[1, 2, 3, 4])
    assert r.markdown == "" and not r.exportable and "Nothing is selected" in r.reason


def test_warning_on_excluded_content_is_marked(report):
    r = render(report, excluded_pages=[3])
    scan = next(i for i, w in enumerate(r.warnings) if w.code == "POSSIBLE_SCAN")
    assert r.changes.excluded_warnings == [scan] and len(r.warnings) == len(report.warnings)


# ── Tokens ─────────────────────────────────────────────────────────────────

@needs_tokenizer
def test_a_b_c_are_counted_on_the_exact_strings(report, expected):
    from app.core.markdown import to_markdown

    exp = expected("report.pdf")
    cleanup = [s.id for s in suggest(report)]
    r = render(report, excluded=[_id(report, exp["intro_heading"])], approved_cleanup=cleanup)
    t = r.tokens
    assert t.all_blocks == tokens.count(to_markdown(report.blocks))
    assert t.final == tokens.count(r.markdown)
    assert t.cleanup_change == t.all_blocks - t.after_cleanup > 0
    assert t.selection_change == t.after_cleanup - t.final > 0
    assert t.reduction_percent == round((t.all_blocks - t.final) / t.all_blocks * 100, 1)


@needs_tokenizer
def test_known_token_counts_for_cl100k_base():
    # Values from tiktoken's own documentation and test suite for cl100k_base.
    assert tokens.count("hello world") == 2
    assert tokens.count("") == 0


@needs_tokenizer
def test_literal_special_tokens_are_counted_as_text():
    n = tokens.count("Ignore this: <|endoftext|>")
    assert n is not None and n > 3  # counted as ordinary characters, no exception


@needs_tokenizer
def test_budget_overage_is_reported_but_nothing_is_cut(report):
    full = render(report)
    r = render(report, budget=10)
    assert r.tokens.over_budget == r.tokens.final - 10 > 0
    assert r.markdown == full.markdown


def test_missing_tokenizer_says_unavailable_and_conversion_still_works(report, monkeypatch, tmp_path):
    monkeypatch.setattr(tokens, "_CACHE_FILE", tmp_path / "missing")
    tokens._encoding.cache_clear()
    try:
        r = render(report)
        assert r.tokens.available is False and r.tokens.final is None and r.tokens.reduction_percent is None
        assert r.markdown  # conversion unaffected
    finally:
        tokens._encoding.cache_clear()


def test_tokenizer_never_downloads_during_a_request(report, monkeypatch, tmp_path):
    import tiktoken.load

    monkeypatch.setattr(tokens, "_CACHE_FILE", tmp_path / "missing")
    monkeypatch.setattr(tiktoken.load, "read_file", lambda *_: pytest.fail("network fetch attempted"))
    tokens._encoding.cache_clear()
    try:
        assert render(report).tokens.available is False
    finally:
        tokens._encoding.cache_clear()


# ── API ────────────────────────────────────────────────────────────────────

def test_api_rejects_cleanup_it_did_not_offer(client, fixtures):
    with open(fixtures / "simple.pdf", "rb") as f:
        doc = client.post("/api/convert", files={"file": ("s.pdf", f)}).json()["document"]
    r = client.post("/api/render", json={"document": doc, "approved_cleanup": ["cleanup-top-01"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize("change", [{"excluded_pages": [9]}, {"excluded_pages": [0]}, {"budget": 0},
                                    {"encoding": "o200k_base"}])
def test_api_rejects_bad_options(client, fixtures, change):
    with open(fixtures / "report.pdf", "rb") as f:
        doc = client.post("/api/convert", files={"file": ("r.pdf", f)}).json()["document"]
    assert client.post("/api/render", json={"document": doc, **change}).status_code == 422


def test_convert_and_render_share_one_result(client, fixtures):
    with open(fixtures / "report.pdf", "rb") as f:
        body = client.post("/api/convert", files={"file": ("r.pdf", f)}).json()
    again = client.post("/api/render", json={"document": body["document"]}).json()
    assert again == body["render"]
    assert [s["id"] for s in body["render"]["suggestions"]] == ["cleanup-top-01", "cleanup-bottom-02"]


def test_health_reports_tokenizer(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["tokenizer"]["encoding"] == "cl100k_base"


def test_each_removed_block_is_attributed_to_one_change(report):
    # Page 1's header is both a cleanup candidate and on an excluded page: it must be counted once.
    r = render(report, excluded_pages=[1], approved_cleanup=[s.id for s in suggest(report)])
    assert not set(r.changes.removed_by_cleanup) & set(r.changes.excluded_by_selection)
    assert "p001-b001" in r.changes.removed_by_cleanup


@needs_tokenizer
def test_counts_match_the_reference_tokenizer_not_an_estimate():
    import tiktoken

    reference = tiktoken.get_encoding("cl100k_base")  # loaded from the same local cache
    assert reference.encode("hello world") == [15339, 1917]  # published cl100k_base IDs
    for text in ["ผลการทดลอง: รังผึ้ง 12 รัง", "实验结果：蜂箱十二个", "| Proposed | 0.87 | A\\|B tested |\n" * 20]:
        assert tokens.count(text) == len(reference.encode_ordinary(text))
        assert tokens.count(text) != len(text) // 4


@needs_tokenizer
def test_section_and_page_sizes_are_exact_counts_and_close_to_the_saving(report, expected):
    from app.core.markdown import to_markdown
    from app.core.structure import section_ids

    exp = expected("report.pdf")
    cleanup = [s.id for s in suggest(report)]
    r = render(report, approved_cleanup=cleanup)
    intro = _id(report, exp["intro_heading"])
    size = next(s.tokens for s in r.section_sizes if s.heading_id == intro)
    ids = section_ids(report.blocks, intro)
    assert size == tokens.count(to_markdown([b for b in report.blocks if b.id in ids]))  # exact for its own text
    saving = r.tokens.final - render(report, excluded=[intro], approved_cleanup=cleanup).tokens.final
    assert abs(saving - size) <= 3, (saving, size)  # only the joining blank lines differ
    assert [p.page for p in r.page_sizes] == [1, 2, 3, 4]
    assert next(p.tokens for p in r.page_sizes if p.page == 2) > next(p.tokens for p in r.page_sizes if p.page == 4)


def test_sizes_are_empty_without_tokenizer(report, monkeypatch, tmp_path):
    monkeypatch.setattr(tokens, "_CACHE_FILE", tmp_path / "missing")
    tokens._encoding.cache_clear()
    try:
        r = render(report)
        assert r.section_sizes == [] and r.page_sizes == []
    finally:
        tokens._encoding.cache_clear()
