"""DOCX adapter: python-docx body traversal -> the same block model as PDFs.

Word has no fixed pages (pagination depends on the printer, fonts and window),
so sources are body element indexes, never invented page numbers.
"""

import re
from importlib.metadata import version
from pathlib import Path

import docx
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph

from app.core.errors import ConversionError
from app.core.model import (Document, DocxSource, ExtractionWarning, Heading, ListItem, Location, Paragraph,
                            ParserInfo, Table)
from app.core.structure import assign_heading_paths, looks_like_header_row

PARSER = ParserInfo(name="contextmd-docx", version=f"1+python-docx-{version('python-docx')}")
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_HEADING_STYLE = re.compile(r"^Heading ([1-6])$")
_LIST_STYLE = re.compile(r"^List (Bullet|Number|Paragraph)(?: ([2-9]))?$")


def _numbering_is_ordered(paragraph: DocxParagraph, num_id: int, level: int) -> bool | None:
    """Look the list up in numbering.xml: 'bullet' means unordered. None if it cannot be resolved."""
    try:
        numbering = paragraph.part.numbering_part.element
    except (KeyError, NotImplementedError, AttributeError):
        return None
    nums = numbering.xpath(f'./w:num[@w:numId="{num_id}"]/w:abstractNumId/@w:val')
    if not nums:
        return None
    fmt = numbering.xpath(f'./w:abstractNum[@w:abstractNumId="{nums[0]}"]/w:lvl[@w:ilvl="{level}"]/w:numFmt/@w:val')
    return None if not fmt else fmt[0] != "bullet"


def _list_info(p: DocxParagraph):
    """(level, ordered) if the paragraph is a list item, else None."""
    style = p.style.name if p.style is not None else ""
    numpr = p._p.pPr.numPr if p._p.pPr is not None else None
    m = _LIST_STYLE.match(style)
    if numpr is not None and numpr.numId is not None and numpr.numId.val != 0:
        level = numpr.ilvl.val if numpr.ilvl is not None else 0
        ordered = _numbering_is_ordered(p, numpr.numId.val, level)
        if ordered is None:
            ordered = bool(m and m.group(1) == "Number")
        return level, ordered
    if m and m.group(1) in ("Bullet", "Number"):
        return (int(m.group(2)) - 1 if m.group(2) else 0), m.group(1) == "Number"
    return None


def _paragraph_text(p: DocxParagraph) -> str:
    """Text as if tracked changes were accepted: insertions included, deletions left out.

    python-docx's paragraph.text skips runs inside <w:ins>, so an inserted sentence
    would silently disappear. Deleted text is stored as <w:delText>, which is never read.
    """
    if not p._p.xpath(".//w:ins"):
        return p.text
    parts = []
    for el in p._p.iter(f"{W}t", f"{W}tab", f"{W}br", f"{W}cr"):
        if el.xpath("ancestor::w:del | ancestor::w:moveFrom"):
            continue
        parts.append(el.text or "" if el.tag == f"{W}t" else "\t" if el.tag == f"{W}tab" else "\n")
    return "".join(parts)


def _cell_text(cell, notes: set) -> str:
    parts = [p.text for p in cell.paragraphs]
    for inner in cell.tables:  # nested table: keep its text inside the cell, and warn
        notes.add("nested")
        for row in inner.rows:
            parts.append(" | ".join(_cell_text(c, notes) for c in row.cells))
    return " ".join(" ".join(parts).split())


def _table_rows(t: DocxTable, notes: set):
    rows = []
    for row in t.rows:
        seen, values = set(), []
        for cell in row.cells:
            if id(cell._tc) in seen:  # a merged cell repeats: keep its text once
                notes.add("merged")
                values.append("")
                continue
            seen.add(id(cell._tc))
            values.append(_cell_text(cell, notes))
        rows.append(values)
    # vertical merges: the cell below repeats the same <w:tc>, already blanked above via vMerge "continue"
    for tc in t._tbl.iter(f"{W}vMerge"):
        if tc.get(f"{W}val") in (None, "continue"):
            notes.add("merged")
    width = max(len(r) for r in rows)
    return tuple(tuple(r + [""] * (width - len(r))) for r in rows)


def _bold_first_row(t: DocxTable) -> bool:
    runs = [r for c in t.rows[0].cells for p in c.paragraphs for r in p.runs if r.text.strip()]
    return bool(runs) and all(r.bold for r in runs)


def parse_docx(path: Path, display_name: str) -> Document:
    try:
        d = docx.Document(str(path))
    except Exception:  # python-docx raises several types for damaged packages
        raise ConversionError(422, "DOCX_MALFORMED", "This file could not be read as a Word document.",
                              "Check that it opens in Word, or save it again as .docx.") from None

    blocks, warnings = [], []
    body = d.element.body
    if body.xpath(".//w:ins | .//w:del | .//w:moveFrom | .//w:moveTo"):
        warnings.append(ExtractionWarning(
            code="TRACKED_CHANGES", severity="warning", location=Location(),
            reason="This document has tracked changes. They were read as if accepted: insertions are included "
                   "and deletions are left out.",
            action="If that is not the version you want, accept or reject the changes in Word and convert again."))
    if body.xpath(".//w:drawing | .//w:pict"):
        warnings.append(ExtractionWarning(
            code="IMAGES_NOT_EXTRACTED", severity="info", location=Location(),
            reason="This document contains pictures. Text or data inside them is not in the output.",
            action="Check pictures and charts in the original, and add what matters by hand."))

    for index, item in enumerate(d.iter_inner_content()):
        bid = f"e{index:04d}"
        source = DocxSource(element=index)
        if isinstance(item, DocxTable):
            notes: set = set()
            rows = _table_rows(item, notes)
            if not any(any(c for c in r) for r in rows):
                continue
            if _bold_first_row(item) or item.rows[0]._tr.trPr is not None and item.rows[0]._tr.trPr.xpath("./w:tblHeader"):
                header_rows, inferred = 1, False
            elif looks_like_header_row(rows):
                header_rows, inferred = 1, True
            else:
                header_rows, inferred = 0, False
            blocks.append(Table(id=bid, source=source, rows=rows, header_rows=header_rows, header_inferred=inferred))
            if "merged" in notes:
                warnings.append(ExtractionWarning(
                    code="MERGED_CELLS", severity="warning", location=Location(element=index), block_ids=(bid,),
                    reason="This table has merged cells. Each value is kept once, so some rows may look incomplete.",
                    action="Compare the table with the original."))
            if "nested" in notes:
                warnings.append(ExtractionWarning(
                    code="NESTED_TABLE", severity="warning", location=Location(element=index), block_ids=(bid,),
                    reason="This table contains another table. Its text was kept inside the outer cell.",
                    action="Compare the table with the original."))
            continue

        text = _paragraph_text(item).rstrip()  # trailing spaces would become a Markdown line break
        if not text.strip():
            continue
        style = item.style.name if item.style is not None else ""
        heading = _HEADING_STYLE.match(style)
        if heading or style == "Title":
            blocks.append(Heading(id=bid, source=source, text=" ".join(text.split()),
                                  level=int(heading.group(1)) if heading else 1))
        elif (info := _list_info(item)) is not None:
            blocks.append(ListItem(id=bid, source=source, text=text, level=info[0], ordered=info[1]))
        else:
            blocks.append(Paragraph(id=bid, source=source, text=text))

    if not blocks:
        warnings.append(ExtractionWarning(
            code="NO_TEXT_RECOVERED", severity="error", location=Location(),
            reason="No text was found in the body of this document.",
            action="Text in headers, footers, text boxes or pictures is not read by this version."))
    return Document(display_name=display_name, format="docx", parser=PARSER, page_count=None,
                    blocks=assign_heading_paths(blocks), warnings=warnings)
