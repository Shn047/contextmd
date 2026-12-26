"""PDF adapter: pdfplumber words and ruled tables -> ordered blocks with page positions and warnings.

pdfplumber is used because it exposes word positions, font names and sizes,
images, and ruled-table detection. Every heuristic below is deliberately
conservative: when unsure, keep the text once and warn, rather than guess.
Thresholds are named constants so they can be tuned and cited.
"""

from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from statistics import median

import pdfplumber
from pdfminer.pdfdocument import PDFEncryptionError, PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError
from pdfminer.psparser import PSException
from pdfplumber.utils.exceptions import PdfminerException

from app.core.errors import ConversionError
from app.core.model import (Document, ExtractionWarning, Heading, Location, PageSize, Paragraph, ParserInfo, PdfSource,
                            Placeholder, Table)
from app.core.structure import assign_heading_paths, looks_like_header_row

PARSER = ParserInfo(name="contextmd-pdf", version=f"2+pdfplumber-{version('pdfplumber')}")

MARGIN_FRACTION = 0.10       # top/bottom 10% of a page: candidate running headers and footers
HEADING_SIZE_RATIO = 1.15    # a heading is at least 15% larger than the body text...
HEADING_MAX_CHARS = 120      # ...short...
HEADING_MAX_LINES = 2        # ...and at most two lines
MIN_BODY_CHARS = 40          # fewer body characters than this: the page has no real text
SCAN_MIN_IMAGE_FRACTION = 0.03   # with no text, any image covering >= 3% of the page suggests a scan
MIXED_MIN_IMAGE_FRACTION = 0.15  # with text, images covering >= 15% may hold content we cannot read
COLUMN_GAP_PT = 18           # a horizontal gap this wide inside a "line" suggests two columns
COLUMN_MIN_LINES = 5         # ...when at least 5 body lines have one near the middle (D14)


@dataclass
class _Page:
    number: int
    height: float
    width: float
    lines: list = field(default_factory=list)       # body lines, outside tables
    margins: list = field(default_factory=list)     # lines in the top/bottom margin
    tables: list = field(default_factory=list)      # (bbox, rows, header_rows, inferred)
    image_fraction: float = 0.0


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
        gaps = [b["x0"] - a["x1"] for a, b in zip(line["words"], line["words"][1:])]
        line["max_gap"], line["gap_at"] = max(((g, a["x1"] + g / 2) for g, a in zip(gaps, line["words"])),
                                              default=(0.0, 0.0))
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


def _inside(word: dict, bbox) -> bool:
    cx, cy = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
    return bbox[0] <= cx <= bbox[2] and bbox[1] <= cy <= bbox[3]


def _tables(page) -> list:
    """Ruled tables only (drawn lines). Anything smaller than 2x2 stays as text."""
    found = []
    for t in page.find_tables():
        rows = t.extract()
        if len(rows) < 2 or len(rows[0]) < 2:
            continue
        clean = [tuple("" if c is None else " ".join(c.split()) for c in r) for r in rows]
        if not any(any(c for c in r) for r in clean):
            continue
        missing = sum(c is None for r in rows for c in r)  # None = a cell pdfplumber could not place (e.g. merged)
        bold_first = False
        first_cells = [c for c in t.rows[0].cells if c]
        if first_cells:
            chars = [ch for c in first_cells for ch in page.crop(c).chars if ch["text"].strip()]
            bold_first = bool(chars) and all("Bold" in ch.get("fontname", "") for ch in chars)
        if bold_first:
            header_rows, inferred = 1, False
        elif looks_like_header_row(clean):
            header_rows, inferred = 1, True
        else:
            header_rows, inferred = 0, False
        found.append((tuple(round(v, 2) for v in t.bbox), clean, header_rows, inferred, missing))
    return found


def _image_fraction(page) -> float:
    area = 0.0
    for im in page.images:
        x0, x1 = max(0, im["x0"]), min(page.width, im["x1"])
        top, bottom = max(0, im["top"]), min(page.height, im["bottom"])
        area += max(0, x1 - x0) * max(0, bottom - top)
    return min(1.0, area / (page.width * page.height))


def _read_pages(pdf) -> list[_Page]:
    pages = []
    for number, page in enumerate(pdf.pages, start=1):
        p = _Page(number=number, height=page.height, width=page.width, image_fraction=_image_fraction(page))
        p.tables = _tables(page)
        words = page.extract_words(keep_blank_chars=False, extra_attrs=["size", "fontname"])
        # Words inside a detected table are represented by its cells: drop them from the text, so values appear once.
        words = [w for w in words if not any(_inside(w, t[0]) for t in p.tables)]
        margin = page.height * MARGIN_FRACTION
        for line in _lines(words):
            in_body = margin <= line["top"] and line["bottom"] <= page.height - margin
            (p.lines if in_body else p.margins).append(line)
        pages.append(p)
    return pages


def _body_font_size(pages: list[_Page]) -> float:
    sizes = [line["size"] for p in pages for line in p.lines for _ in range(len(line["text"]))]
    return median(sizes) if sizes else 0.0


def parse_pdf(path: Path, display_name: str) -> Document:
    try:
        with pdfplumber.open(path) as pdf:
            pages = _read_pages(pdf)
    except (PdfminerException, PDFPasswordIncorrect, PDFEncryptionError, PDFSyntaxError, PSException) as exc:
        # pdfplumber wraps pdfminer's error; unwrap it to tell "locked" from "broken".
        cause = exc.args[0] if isinstance(exc, PdfminerException) and exc.args else exc
        if isinstance(cause, (PDFPasswordIncorrect, PDFEncryptionError)):
            raise ConversionError(422, "PDF_ENCRYPTED", "This PDF is password-protected.",
                                  "Remove the password (for example, print it to a new PDF) and try again.") from None
        raise ConversionError(422, "PDF_MALFORMED", "This file could not be read as a PDF.",
                              "Check that the file opens in a PDF viewer, or export it again.") from None

    body_size = _body_font_size(pages)
    heading_groups = []
    blocks, warnings = [], []

    for p in pages:
        items = [(line["top"], "margin", [line]) for line in p.margins]  # each margin line stays separate
        items += [(g[0]["top"], "body", g) for g in _paragraphs(p.lines)]
        items += [(t[0][1], "table", t) for t in p.tables]
        body_chars = sum(len(l["text"]) for l in p.lines) + sum(len(c) for t in p.tables for r in t[1] for c in r)
        scanned = body_chars < MIN_BODY_CHARS and p.image_fraction >= SCAN_MIN_IMAGE_FRACTION
        if scanned:  # placed after the top margin lines, before the bottom ones
            items.append((p.height * MARGIN_FRACTION, "placeholder", None))
        n = 0
        page_blocks = []
        for top, kind, payload in sorted(items, key=lambda i: i[0]):
            n += 1
            bid = f"p{p.number:03d}-b{n:03d}"
            if kind == "placeholder":
                top = p.height * MARGIN_FRACTION
                page_blocks.append(Placeholder(id=bid, source=PdfSource(page=p.number, bbox=(0, round(top, 2), round(p.width, 2), round(p.height - top, 2))),
                                               text=f"Page {p.number} requires review — no readable text extracted"))
                warnings.append(ExtractionWarning(
                    code="POSSIBLE_SCAN", severity="warning", location=Location(page=p.number), block_ids=(bid,),
                    reason=f"Page {p.number} shows an image but has almost no selectable text. "
                           "It is probably scanned, so its content is missing from the output.",
                    action="Open the original page. Text on it needs OCR, which this version does not do."))
                continue
            if kind == "table":
                bbox, rows, header_rows, inferred, missing = payload
                page_blocks.append(Table(id=bid, source=PdfSource(page=p.number, bbox=bbox), rows=rows,
                                         header_rows=header_rows, header_inferred=inferred))
                if missing:
                    warnings.append(ExtractionWarning(
                        code="TABLE_STRUCTURE_UNCERTAIN", severity="warning", location=Location(page=p.number),
                        block_ids=(bid,), reason=f"{missing} table cell(s) could not be placed, for example merged cells.",
                        action="Compare the table with the original page."))
                continue
            group = payload
            bbox = (round(min(l["x0"] for l in group), 2), round(group[0]["top"], 2),
                    round(max(l["x1"] for l in group), 2), round(group[-1]["bottom"], 2))
            text = " ".join(l["text"] for l in group)
            size = median(l["size"] for l in group)
            is_heading = (kind == "body" and body_size and size >= body_size * HEADING_SIZE_RATIO
                          and len(text) <= HEADING_MAX_CHARS and len(group) <= HEADING_MAX_LINES
                          and not text.rstrip().endswith((".", ",", ";", ":")))
            source = PdfSource(page=p.number, bbox=bbox)
            if is_heading:
                heading_groups.append((bid, round(size * 2) / 2))
                page_blocks.append(Heading(id=bid, source=source, text=text, level=1))  # level set below
            else:
                page_blocks.append(Paragraph(id=bid, source=source, text=text, region=kind))

        if scanned:
            pass  # warned above, next to its placeholder
        elif body_chars < MIN_BODY_CHARS:
            warnings.append(ExtractionWarning(
                code="BLANK_PAGE", severity="info", location=Location(page=p.number),
                reason=f"Page {p.number} has no text and no images.", action="No action needed if the page is blank."))
        elif p.image_fraction >= MIXED_MIN_IMAGE_FRACTION:
            warnings.append(ExtractionWarning(
                code="IMAGES_NOT_EXTRACTED", severity="warning", location=Location(page=p.number),
                reason=f"About {round(p.image_fraction * 100)}% of page {p.number} is images. "
                       "Text or data inside them is not in the output.",
                action="Check the page for charts or pictures of text, and add what matters by hand."))

        split = [l for l in p.lines if l["max_gap"] >= COLUMN_GAP_PT and 0.3 * p.width <= l["gap_at"] <= 0.7 * p.width]
        if len(split) >= COLUMN_MIN_LINES:
            warnings.append(ExtractionWarning(
                code="MULTI_COLUMN", severity="warning", location=Location(page=p.number),
                reason=f"Page {p.number} looks like it has two columns. Lines from both columns may be joined in the wrong order.",
                action="Read this page against the original, or select only the parts you need."))
        blocks += page_blocks

    # Heading levels: the largest heading size is level 1, the next level 2, and so on (at most 3 levels).
    sizes = sorted({s for _, s in heading_groups}, reverse=True)
    level_of = {bid: min(sizes.index(s) + 1, 3) for bid, s in heading_groups}
    blocks = [b.model_copy(update={"level": level_of[b.id]}) if b.id in level_of else b for b in blocks]

    if not any(b.region == "body" and b.kind != "placeholder" for b in blocks):
        warnings.append(ExtractionWarning(
            code="NO_TEXT_RECOVERED", severity="error", location=Location(),
            reason="No readable text was found in this PDF.",
            action="The file is probably scanned. It needs OCR, which this version does not do."))

    return Document(display_name=display_name, format="pdf", parser=PARSER, page_count=len(pages),
                    pages=tuple(PageSize(width=round(p.width, 2), height=round(p.height, 2)) for p in pages),
                    blocks=assign_heading_paths(blocks), warnings=warnings)
