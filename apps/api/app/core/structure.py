"""Format-independent structure helpers used by both adapters."""

import re

from app.core.model import Heading

_NUMBER = re.compile(r"^[\s(+\-−]*[\d.,]+%?\)?\s*$")


def _numeric(value: str) -> bool:
    return bool(value) and bool(_NUMBER.match(value))


def looks_like_header_row(rows) -> bool:
    """A cautious guess that the first row is a header: every cell is filled and
    not a number, while some cell below it is a number. Marked as *inferred*,
    so the interface can show it is a guess."""
    if len(rows) < 2:
        return False
    first = rows[0]
    if not all(first) or any(_numeric(c) for c in first):
        return False
    return any(_numeric(c) for r in rows[1:] for c in r)


def assign_heading_paths(blocks):
    """Give every block the list of headings above it, e.g. ("Results", "Table 1")."""
    out, stack = [], []  # stack of (level, text)
    for b in blocks:
        if isinstance(b, Heading):
            while stack and stack[-1][0] >= b.level:
                stack.pop()
            path = tuple(t for _, t in stack)
            stack.append((b.level, " ".join(b.text.split())))
        elif b.region == "margin":
            path = ()  # running headers and page numbers belong to no section
        else:
            path = tuple(t for _, t in stack)
        out.append(b.model_copy(update={"heading_path": path}) if b.heading_path != path else b)
    return out


def section_ids(blocks, heading_id: str) -> set[str]:
    """The heading and everything under it, up to the next heading of the same or higher rank.

    Margin lines (running headers, page numbers) are not part of any section:
    leaving out the introduction must not silently remove page 2's header.
    Those are handled by cleanup instead.
    """
    out, inside, level = set(), False, 0
    for b in blocks:
        if b.id == heading_id:
            inside, level = True, b.level
            out.add(b.id)
            continue
        if inside:
            if isinstance(b, Heading) and b.level <= level:
                break
            if b.region != "margin":
                out.add(b.id)
    return out
