"""PDF adapter: pdfplumber words -> lines -> paragraph blocks with page positions.

pdfplumber is used because it exposes word positions and font sizes (and,
later, ruled-table detection), which we need to say *where* text came from.
"""

from importlib.metadata import version
from pathlib import Path
from statistics import median

import pdfplumber
from pdfminer.pdfdocument import PDFEncryptionError, PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSException
from pdfplumber.utils.exceptions import PdfminerException

from app.core.errors import ConversionError
from app.core.model import Document, Paragraph, ParserInfo, PdfSource

PARSER = ParserInfo(name="contextmd-pdf", version=f"1+pdfplumber-{version('pdfplumber')}")
MARGIN_FRACTION = 0.10  # top and bottom 10% of the page: candidate running headers/footers


def _lines(words: list[dict]) -> list[dict]:
    """Group words into visual lines: words whose vertical extent overlaps share a line."""
    lines: list[dict] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        line = lines[-1] if lines else None
        if line and w["top"] < line["bottom"] - 0.5 * min(line["height"], w["bottom"] - w["top"]):
            line["words"].append(w)
            line["bottom"] = max(line["bottom"], w["bottom"])
        else:
            lines.append({"words": [w], "top": w["top"], "bottom": w["bottom"], "height": w["bottom"] - w["top"]})
    for line in lines:
        line["words"].sort(key=lambda w: w["x0"])
        line["text"] = " ".join(w["text"] for w in line["words"])
        line["x0"] = min(w["x0"] for w in line["words"])
        line["x1"] = max(w["x1"] for w in line["words"])
        line["size"] = median(w.get("size", line["height"]) for w in line["words"])
    return lines


def _paragraphs(lines: list[dict]) -> list[list[dict]]:
    """Consecutive lines belong to one paragraph unless the gap or font size says otherwise."""
    groups: list[list[dict]] = []
    for line in lines:
        prev = groups[-1][-1] if groups else None
        if prev is not None:
            gap = line["top"] - prev["bottom"]
            same_size = abs(line["size"] - prev["size"]) <= 0.5
            if gap <= 0.6 * min(line["height"], prev["height"]) and same_size:
                groups[-1].append(line)
                continue
        groups.append([line])
    return groups


def parse_pdf(path: Path, display_name: str) -> Document:
    try:
        with pdfplumber.open(path) as pdf:
            blocks = []
            for page_no, page in enumerate(pdf.pages, start=1):
                margin = page.height * MARGIN_FRACTION
                words = page.extract_words(keep_blank_chars=False, extra_attrs=["size"])
                lines = _lines(words)
                body = [l for l in lines if margin <= l["top"] and l["bottom"] <= page.height - margin]
                edges = [l for l in lines if l not in body]
                items = [(l["top"], "margin", [l]) for l in edges]  # each margin line stays separate
                items += [(g[0]["top"], "body", g) for g in _paragraphs(body)]
                for n, (_, region, group) in enumerate(sorted(items, key=lambda i: i[0]), start=1):
                    bbox = (
                        round(min(l["x0"] for l in group), 2), round(group[0]["top"], 2),
                        round(max(l["x1"] for l in group), 2), round(group[-1]["bottom"], 2),
                    )
                    blocks.append(Paragraph(
                        id=f"p{page_no:03d}-b{n:03d}",
                        source=PdfSource(page=page_no, bbox=bbox),
                        text=" ".join(l["text"] for l in group),
                        region=region,
                    ))
            return Document(display_name=display_name, format="pdf", parser=PARSER,
                            page_count=len(pdf.pages), blocks=blocks)
    except (PdfminerException, PDFPasswordIncorrect, PDFEncryptionError, PDFSyntaxError, PSException) as exc:
        # pdfplumber wraps pdfminer's error; unwrap it to tell "locked" from "broken".
        cause = exc.args[0] if isinstance(exc, PdfminerException) and exc.args else exc
        if isinstance(cause, (PDFPasswordIncorrect, PDFEncryptionError)):
            raise ConversionError(422, "PDF_ENCRYPTED", "This PDF is password-protected.",
                                  "Remove the password (for example, print it to a new PDF) and try again.") from None
        raise ConversionError(422, "PDF_MALFORMED", "This file could not be read as a PDF.",
                              "Check that the file opens in a PDF viewer, or export it again.") from None
