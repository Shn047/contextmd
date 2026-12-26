"""The serializer: literal text, minimal escaping, stable spacing."""

import pytest

from app.core.markdown import to_markdown
from app.core.model import Code, Heading, ListItem, Paragraph, Placeholder, PdfSource, Table

SRC = PdfSource(page=1, bbox=(0, 0, 1, 1))


def para(text, i=1):
    return Paragraph(id=f"p001-b{i:03d}", source=SRC, text=text)


def test_empty_output_is_empty_string():
    assert to_markdown([]) == ""


def test_lf_one_blank_line_between_blocks_one_final_newline():
    assert to_markdown([para("One.", 1), para("Two.", 2)]) == "One.\n\nTwo.\n"


@pytest.mark.parametrize("text, expected", [
    ("# not a heading", "\\# not a heading"),
    ("- not a list", "\\- not a list"),
    ("1. not a list", "1\\. not a list"),
    ("> not a quote", "\\> not a quote"),
    ("```", "\\```"),
    ("2026 was a year", "2026 was a year"),      # digits without "." stay as they are
    ("a * b and snake_case", "a * b and snake_case"),  # inline characters are left alone (decision D3)
    ("#hashtag", "#hashtag"),                     # no space after #: not a heading in GFM
])
def test_only_structural_markers_are_escaped(text, expected):
    assert to_markdown([para(text)]) == expected + "\n"


def test_unicode_and_whitespace_inside_text_survive():
    text = "ผลการทดลอง 实验结果 — naïve café"
    assert to_markdown([para(text)]) == text + "\n"


def test_table_escapes_pipes_and_keeps_blanks_and_signs():
    t = Table(id="p001-b001", source=SRC, header_rows=1,
              rows=(("Method", "Score"), ("A|B", "-0.81"), ("Blank", "")))
    assert to_markdown([t]) == (
        "| Method | Score |\n"
        "| --- | --- |\n"
        "| A\\|B | -0.81 |\n"
        "| Blank |  |\n"
    )


def test_table_without_reliable_header_gets_neutral_labels_and_keeps_first_row():
    t = Table(id="p001-b001", source=SRC, header_rows=0, rows=(("x", "1"), ("y", "2")))
    assert to_markdown([t]).splitlines()[:3] == ["| Column 1 | Column 2 |", "| --- | --- |", "| x | 1 |"]


def test_code_fence_is_longer_than_any_backticks_inside():
    md = to_markdown([Code(id="p001-b001", source=SRC, text="a ``` b")])
    assert md.startswith("````\n") and md.endswith("\n````\n")


def test_list_items_stay_together_and_headings_and_placeholders_render():
    blocks = [Heading(id="p001-b001", source=SRC, text="Results", level=2),
              ListItem(id="p001-b002", source=SRC, text="first"),
              ListItem(id="p001-b003", source=SRC, text="second"),
              Placeholder(id="p001-b004", source=SRC, text="Page 3 requires review")]
    assert to_markdown(blocks) == "## Results\n\n- first\n- second\n\n[Page 3 requires review]\n"


def test_invalid_shapes_are_rejected_at_the_boundary():
    with pytest.raises(ValueError):
        Table(id="p001-b001", source=SRC, rows=(("a", "b"), ("c",)))
    with pytest.raises(ValueError):
        Heading(id="p001-b001", source=SRC, text="x", level=9)


def test_spans_slice_the_exact_markdown_in_utf16_units():
    from app.core.markdown import to_markdown_with_spans
    from app.core.model import DocxSource, Paragraph

    texts = ["Plain", "Thai ผล and Chinese 结果", "Outside the BMP: \U0001F41D bee", "After it"]
    blocks = [Paragraph(id=f"e{i:04d}", source=DocxSource(element=i), text=t) for i, t in enumerate(texts)]
    md, spans = to_markdown_with_spans(blocks)
    units = md.encode("utf-16-le")
    for (bid, start, end), text in zip(spans, texts):
        assert units[start * 2:end * 2].decode("utf-16-le") == text
