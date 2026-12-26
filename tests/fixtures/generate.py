"""Generate deterministic test documents with invented content.

    uv run python -m tests.fixtures.generate        # writes tests/fixtures/generated/

Expected values come from the strings below (the generator's input), never
from running the parser under test.
"""

import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parent / "generated"

SIMPLE_PARAGRAPHS = [
    "Field notes on urban beekeeping",
    "Rooftop hives in three districts were observed for twelve weeks. Each hive was weighed every "
    "Monday morning, and the weights were recorded to the nearest tenth of a kilogram so that changes "
    "in honey stores could be compared across sites.",
    "Hives near the river gained weight fastest in the first month. The likely reason is the row of "
    "flowering trees along the bank, although the study did not measure nectar directly.",
    "Sentinel sentence: the quick brown fox counts 42 hives.",
]


def _doc(path: Path):
    # invariant=True removes the creation date and random ID, so the same input gives the same bytes.
    return SimpleDocTemplate(str(path), pagesize=A4, invariant=True, title="Fixture", author="ContextMD tests",
                             leftMargin=72, rightMargin=72, topMargin=100, bottomMargin=100)


def simple_pdf(path: Path) -> dict:
    title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=18, leading=22)
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=11, leading=14)
    story = [Paragraph(SIMPLE_PARAGRAPHS[0], title), Spacer(1, 14)]
    for text in SIMPLE_PARAGRAPHS[1:]:
        story += [Paragraph(text, body), Spacer(1, 10)]
    _doc(path).build(story)
    return {"paragraphs": SIMPLE_PARAGRAPHS, "pages": 1}


def encrypted_pdf(path: Path) -> dict:
    from reportlab.lib.pdfencrypt import StandardEncryption
    from reportlab.pdfgen.canvas import Canvas

    c = Canvas(str(path), pagesize=A4, invariant=True,
               encrypt=StandardEncryption("fixture-password", canPrint=0))
    c.drawString(72, 700, "Locked fixture text.")
    c.save()
    return {"error": "PDF_ENCRYPTED"}


FIXTURES = {"simple.pdf": simple_pdf, "encrypted.pdf": encrypted_pdf}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, build in FIXTURES.items():
        expected = build(OUT / name)
        (OUT / f"{name}.expected.json").write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
        print(f"wrote {OUT / name}")


if __name__ == "__main__":
    main()
