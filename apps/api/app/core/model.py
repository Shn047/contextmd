"""The document model: the one contract between parsers, cleanup, rendering and the browser.

Design rules (see docs/decisions.md):
- Raw blocks are immutable. User choices (exclusions, approved cleanup) are
  stored separately, keyed by block ID, and the output is rebuilt from the
  original blocks every time. Reset is therefore exact by construction.
- Text is stored as plain text; Markdown syntax is added only by the serializer.
- Each block kind is its own class, so invalid shapes (a table with no rows,
  a heading at level 9) are rejected at the boundary, not discovered later.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = 1

BlockId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{1,40}$")]
Text = Annotated[str, Field(max_length=200_000)]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PdfSource(Frozen):
    kind: Literal["pdf"] = "pdf"
    page: int = Field(ge=1)
    # Page points, origin at the top left: (x0, top, x1, bottom).
    bbox: tuple[float, float, float, float]


class DocxSource(Frozen):
    kind: Literal["docx"] = "docx"
    element: int = Field(ge=0)  # index of the element in the document body; Word has no fixed pages


Source = Annotated[PdfSource | DocxSource, Field(discriminator="kind")]


class BlockBase(Frozen):
    id: BlockId
    source: Source
    heading_path: tuple[str, ...] = ()
    # "margin" marks running headers/footers and page numbers: kept, but
    # candidates for (opt-in) cleanup.
    region: Literal["body", "margin"] = "body"


class Heading(BlockBase):
    kind: Literal["heading"] = "heading"
    text: Text = Field(min_length=1)
    level: int = Field(ge=1, le=6)


class Paragraph(BlockBase):
    kind: Literal["paragraph"] = "paragraph"
    text: Text = Field(min_length=1)


class ListItem(BlockBase):
    kind: Literal["list_item"] = "list_item"
    text: Text = Field(min_length=1)
    level: int = Field(default=0, ge=0, le=8)
    ordered: bool = False


class Code(BlockBase):
    kind: Literal["code"] = "code"
    text: Text = Field(min_length=1)


class Table(BlockBase):
    kind: Literal["table"] = "table"
    rows: tuple[tuple[str, ...], ...] = Field(min_length=1, max_length=5_000)
    header_rows: int = Field(default=0, ge=0)
    # True when the header row is a guess (not bold or marked as a header in the source).
    # With header_rows == 0, the serializer writes neutral labels "Column 1", "Column 2", ...
    header_inferred: bool = False

    @model_validator(mode="after")
    def _rectangular(self):
        width = len(self.rows[0])
        if width == 0 or any(len(r) != width for r in self.rows):
            raise ValueError("table rows must be non-empty and the same width")
        if self.header_rows > len(self.rows):
            raise ValueError("header_rows exceeds the number of rows")
        return self


class Placeholder(BlockBase):
    """Visible marker for content that could not be extracted (e.g. an image-only page)."""

    kind: Literal["placeholder"] = "placeholder"
    text: Text = Field(min_length=1)


Block = Annotated[
    Heading | Paragraph | ListItem | Code | Table | Placeholder, Field(discriminator="kind")
]


class Location(Frozen):
    """Where a warning applies. Both fields empty means the whole file."""
    page: int | None = Field(default=None, ge=1)
    element: int | None = Field(default=None, ge=0)


class ExtractionWarning(Frozen):
    code: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{2,40}$")]
    severity: Literal["info", "warning", "error"]
    location: Location
    block_ids: tuple[BlockId, ...] = ()
    reason: Annotated[str, Field(min_length=1, max_length=500)]
    action: Annotated[str, Field(min_length=1, max_length=500)]


class PageSize(Frozen):
    width: float = Field(gt=0, le=20_000)   # PDF points
    height: float = Field(gt=0, le=20_000)


class ParserInfo(Frozen):
    name: str
    version: str


class Document(Frozen):
    schema_version: Literal[1] = SCHEMA_VERSION
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    format: Literal["pdf", "docx"]
    parser: ParserInfo
    page_count: int | None = Field(default=None, ge=0)  # PDFs only
    pages: tuple[PageSize, ...] = Field(default=(), max_length=10_000)  # PDFs only, one per page
    blocks: tuple[Block, ...] = Field(max_length=50_000)
    warnings: tuple[ExtractionWarning, ...] = Field(default=(), max_length=10_000)

    @model_validator(mode="after")
    def _consistent(self):
        ids = [b.id for b in self.blocks]
        if len(ids) != len(set(ids)):
            raise ValueError("block IDs must be unique")
        known = set(ids)
        for w in self.warnings:
            unknown = [i for i in w.block_ids if i not in known]
            if unknown:
                raise ValueError(f"warning {w.code} refers to unknown blocks {unknown}")
        if self.format == "pdf" and len(self.pages) != self.page_count:
            raise ValueError("a PDF needs one page size per page")
        if self.format == "docx" and (self.pages or self.page_count is not None):
            raise ValueError("a Word document has no fixed pages")
        for b in self.blocks:
            if (b.source.kind == "pdf") != (self.format == "pdf"):
                raise ValueError(f"block {b.id} has a {b.source.kind} source in a {self.format} document")
            if self.page_count is not None and b.source.kind == "pdf" and b.source.page > self.page_count:
                raise ValueError(f"block {b.id} is on page {b.source.page} of {self.page_count}")
        return self
