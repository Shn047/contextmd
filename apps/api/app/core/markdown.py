"""The only Markdown serializer. Preview, counts, copy, download and benchmarks all use it.

Rules:
- LF line endings, one blank line between blocks, exactly one final newline
  for non-empty output, empty string for empty output.
- Text is kept literally. We escape only what would change the *structure*
  of the output: a line that would start a heading, quote, list or fence, and
  pipes inside table cells. Inline characters such as * and _ are left alone:
  the text is for an LLM, and backslashes everywhere would be noise
  (decision D3 in docs/decisions.md).
"""

import re

from app.core.model import Block, Code, Heading, ListItem, Paragraph, Placeholder, Table

# A line that Markdown would read as structure instead of text.
_BLOCK_START = re.compile(r"^(\s{0,3})(#{1,6}(?=\s|$)|>|[-+*](?=\s)|\d{1,9}[.)](?=\s)|`{3,}|~{3,}|={3,}\s*$|-{3,}\s*$)")


def _escape_line(line: str) -> str:
    m = _BLOCK_START.match(line)
    if not m:
        return line
    indent, marker = m.group(1), m.group(2)
    if marker[0].isdigit():  # "1. text" -> "1\. text"
        digits = marker[:-1]
        return indent + digits + "\\" + marker[-1] + line[m.end():]
    return indent + "\\" + line[len(indent):]


def _escape_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(_escape_line(line) for line in text.split("\n"))


def _cell(value: str) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    value = value.replace("\\", "\\\\").replace("|", "\\|")
    return value.replace("\n", "<br>")  # GFM tables cannot hold a raw newline


def _table(t: Table) -> str:
    rows = [[_cell(c) for c in r] for r in t.rows]
    width = len(rows[0])
    if t.header_rows >= 1:
        header, body = rows[0], rows[t.header_rows:]
        extra_header_rows = rows[1:t.header_rows]  # GFM has one header row; keep any others as data
        body = extra_header_rows + body
    else:
        header, body = [f"Column {i + 1}" for i in range(width)], rows
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join([" --- "] * width) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in body]
    return "\n".join(lines)


def _code(text: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text}\n{fence}"


def block_to_markdown(block: Block) -> str:
    if isinstance(block, Heading):
        return "#" * block.level + " " + " ".join(block.text.split())
    if isinstance(block, Paragraph):
        return _escape_text(block.text)
    if isinstance(block, ListItem):
        marker = "1." if block.ordered else "-"
        return "  " * block.level + marker + " " + _escape_text(block.text).replace("\n", "\n" + "  " * (block.level + 1))
    if isinstance(block, Code):
        return _code(block.text)
    if isinstance(block, Table):
        return _table(block)
    if isinstance(block, Placeholder):
        return "[" + " ".join(block.text.split()) + "]"
    raise TypeError(f"unknown block {type(block).__name__}")


def _utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def to_markdown_with_spans(blocks) -> tuple[str, list[tuple[str, int, int]]]:
    """The Markdown plus where each block sits in it, as (block_id, start, end).

    Offsets count UTF-16 code units, the unit JavaScript strings use, so the
    browser can slice the exact string it received (Python counts code points,
    which differ for characters outside the Basic Multilingual Plane).
    """
    parts, spans = [], []
    previous, pos = None, 0
    for block in blocks:
        md = block_to_markdown(block)
        # Consecutive items of the same list type stay together; a bullet list followed by a
        # numbered list (or any other change) is separated by a blank line.
        same_list = isinstance(block, ListItem) and isinstance(previous, ListItem) and block.ordered == previous.ordered
        if previous is not None:
            sep = "\n" if same_list else "\n\n"
            parts.append(sep)
            pos += len(sep)
        parts.append(md)
        length = _utf16_len(md)
        spans.append((block.id, pos, pos + length))
        pos += length
        previous = block
    out = "".join(parts)
    return (out + "\n" if out else ""), spans


def to_markdown(blocks) -> str:
    return to_markdown_with_spans(blocks)[0]
