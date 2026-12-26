"""Suggest removing repeated running headers and footers. Nothing is removed unless the user approves it.

Rules (tunable, see docs/decisions.md D19):
- PDFs with at least 3 pages; only lines in the top or bottom 10% (region "margin").
- Lines are compared after collapsing whitespace. A line that is only a page
  counter ("3", "Page 3", "3 of 12", "- 3 -") is compared with its digits replaced,
  so "Page 1" ... "Page 4" form one group. The original text is never changed.
- A group is suggested when it appears on >= 3 distinct pages and >= 60% of all pages.
- Body text, tables and placeholders are never candidates, even if repeated.
"""

import re
from typing import Literal

from app.core.model import BlockId, Document, Frozen, Paragraph

MIN_PAGES = 3
MIN_SHARE = 0.6
_COUNTER = re.compile(r"^(?:page\s+)?[-–—]?\s*\d{1,5}\s*[-–—]?(?:\s*(?:of|/)\s*\d{1,5})?$", re.IGNORECASE)


class CleanupSuggestion(Frozen):
    id: BlockId
    kind: Literal["repeated_margin"] = "repeated_margin"
    position: Literal["top", "bottom"]
    text: str            # the first occurrence, exactly as extracted
    pages: tuple[int, ...]
    block_ids: tuple[BlockId, ...]


def comparison_key(text: str) -> str:
    t = " ".join(text.split())
    return re.sub(r"\d+", "#", t.lower()) if _COUNTER.match(t) else t


def suggest(document: Document) -> list[CleanupSuggestion]:
    if document.format != "pdf" or (document.page_count or 0) < MIN_PAGES:
        return []
    groups: dict[tuple[str, str], list] = {}
    for b in document.blocks:
        if b.region != "margin" or not isinstance(b, Paragraph):
            continue
        height = document.pages[b.source.page - 1].height
        position = "top" if b.source.bbox[1] < height / 2 else "bottom"
        groups.setdefault((position, comparison_key(b.text)), []).append(b)

    found = []
    for (position, _), members in groups.items():
        pages = sorted({b.source.page for b in members})
        if len(pages) >= MIN_PAGES and len(pages) >= MIN_SHARE * document.page_count:
            found.append((position, members[0].id, members, pages))
    found.sort(key=lambda f: (f[0] != "top", f[1]))  # top first, then by first appearance
    return [CleanupSuggestion(id=f"cleanup-{position}-{i:02d}", position=position, text=members[0].text,
                              pages=tuple(pages), block_ids=tuple(b.id for b in members))
            for i, (position, _, members, pages) in enumerate(found, start=1)]
