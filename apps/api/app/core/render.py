"""Rebuild the output from the original blocks plus the user's choices. Used by both API routes.

Every call starts from the untouched blocks and applies the choices as sets:
    removed by cleanup   R = blocks of the approved suggestions
    left out by the user S = excluded blocks + whole sections of excluded headings + excluded pages
    A = all blocks, B = all - R, C = all - R - S
Sets make the result independent of the order of the user's clicks, and a
choice can never be applied twice. Reset = empty choices = the original output.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core import tokens
from app.core.cleanup import CleanupSuggestion, suggest
from app.core.markdown import to_markdown, to_markdown_with_spans
from app.core.model import BlockId, Document, ExtractionWarning, Heading
from app.core.structure import section_ids


class RenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document: Document
    excluded: Annotated[list[BlockId], Field(max_length=50_000)] = []       # a heading ID leaves out its section
    excluded_pages: Annotated[list[int], Field(max_length=10_000)] = []
    approved_cleanup: Annotated[list[BlockId], Field(max_length=1_000)] = []
    encoding: Literal["cl100k_base"] = "cl100k_base"
    budget: int | None = Field(default=None, ge=1, le=10_000_000)

    @model_validator(mode="after")
    def _references(self):
        for name in ("excluded", "excluded_pages", "approved_cleanup"):
            values = getattr(self, name)
            if len(values) != len(set(values)):
                raise ValueError(f"{name} must not repeat a value")
        known = {b.id for b in self.document.blocks}
        unknown = [i for i in self.excluded if i not in known]
        if unknown:
            raise ValueError(f"excluded IDs not in the document: {unknown[:5]}")
        pages = self.document.page_count or 0
        bad_pages = [p for p in self.excluded_pages if not 1 <= p <= pages]
        if bad_pages:
            raise ValueError(f"pages not in the document: {bad_pages[:5]}")
        # Suggestions are recomputed here, never trusted from the client.
        allowed = {s.id for s in suggest(self.document)}
        bad = [c for c in self.approved_cleanup if c not in allowed]
        if bad:
            raise ValueError(f"cleanup operations not offered for this document: {bad[:5]}")
        return self


class Counts(BaseModel):
    blocks_total: int
    blocks_included: int
    characters: int
    utf8_bytes: int


class TokenReport(BaseModel):
    encoding: str
    available: bool
    all_blocks: int | None          # A
    after_cleanup: int | None       # B
    final: int | None               # C
    cleanup_change: int | None      # A - B (negative would mean an increase, shown as such)
    selection_change: int | None    # B - C
    reduction_percent: float | None  # (A - C) / A, only when A > 0
    budget: int | None
    over_budget: int | None         # C - budget when C exceeds it


class Changes(BaseModel):
    removed_by_cleanup: list[str]
    excluded_by_selection: list[str]
    excluded_warnings: list[int]    # indexes into warnings whose content is all left out


class SectionSize(BaseModel):
    heading_id: str
    tokens: int


class PageSize(BaseModel):
    page: int
    tokens: int


class Span(BaseModel):
    block_id: str
    start: int  # UTF-16 offsets into markdown
    end: int


class RenderResult(BaseModel):
    markdown: str
    spans: list[Span]
    counts: Counts
    warnings: list[ExtractionWarning]   # always the full original list
    # Never "complete": the parser returning is not proof that nothing was lost.
    status: Literal["no_issues_detected", "needs_review", "no_text"]
    exportable: bool
    reason: str | None = None           # why export is disabled, when it is
    suggestions: list[CleanupSuggestion]
    changes: Changes
    tokens: TokenReport
    # The token count of each section's / page's own Markdown (after cleanup), so the user can see what a
    # choice is worth before making it. Leaving one out saves about this much: the blank lines joining it to
    # its neighbours are counted in the total but not here. Empty when the tokenizer is unavailable.
    section_sizes: list[SectionSize]
    page_sizes: list[PageSize]


def status_of(document: Document) -> str:
    codes = {w.code for w in document.warnings}
    if "NO_TEXT_RECOVERED" in codes:
        return "no_text"
    if any(w.severity in ("warning", "error") for w in document.warnings):
        return "needs_review"
    return "no_issues_detected"


def render(document: Document, excluded=(), excluded_pages=(), approved_cleanup=(), budget: int | None = None) -> RenderResult:
    blocks = document.blocks
    by_id = {b.id: b for b in blocks}
    suggestions = suggest(document)
    approved = set(approved_cleanup)
    removed = {bid for s in suggestions if s.id in approved for bid in s.block_ids}

    selected_out: set[str] = set()
    for bid in excluded:
        selected_out |= section_ids(blocks, bid) if isinstance(by_id[bid], Heading) else {bid}
    pages = set(excluded_pages)
    selected_out |= {b.id for b in blocks if b.source.kind == "pdf" and b.source.page in pages}
    selected_out -= removed  # each block is attributed to one change only, so A-B and B-C never double count

    after_cleanup = [b for b in blocks if b.id not in removed]
    final = [b for b in after_cleanup if b.id not in selected_out]
    markdown, spans = to_markdown_with_spans(final)

    a, b, c = (tokens.count(to_markdown(x)) for x in (blocks, after_cleanup, final))
    have = a is not None
    token_report = TokenReport(
        encoding=tokens.ENCODING, available=have, all_blocks=a, after_cleanup=b, final=c,
        cleanup_change=a - b if have else None, selection_change=b - c if have else None,
        reduction_percent=round((a - c) / a * 100, 1) if have and a > 0 else None,
        budget=budget, over_budget=(c - budget) if have and budget and c > budget else None)

    section_sizes, page_sizes = [], []
    if have:
        for h in (x for x in blocks if isinstance(x, Heading)):
            ids = section_ids(blocks, h.id)
            section_sizes.append(SectionSize(heading_id=h.id, tokens=tokens.count(
                to_markdown([x for x in after_cleanup if x.id in ids]))))
        for page in range(1, (document.page_count or 0) + 1):
            page_sizes.append(PageSize(page=page, tokens=tokens.count(
                to_markdown([x for x in after_cleanup if x.source.kind == "pdf" and x.source.page == page]))))

    gone = removed | selected_out
    excluded_warnings = []
    for i, w in enumerate(document.warnings):
        if w.block_ids and all(x in gone for x in w.block_ids):
            excluded_warnings.append(i)
        elif not w.block_ids and w.location.page is not None and w.location.page in pages:
            excluded_warnings.append(i)

    status = status_of(document)
    reason = None
    if status == "no_text":
        reason = "No readable text was recovered, so there is nothing reliable to export."
    elif not markdown:
        reason = "Nothing is selected. Include at least one section or page to export."
    return RenderResult(
        markdown=markdown,
        spans=[Span(block_id=i, start=s, end=e) for i, s, e in spans],
        counts=Counts(blocks_total=len(blocks), blocks_included=len(final),
                      characters=len(markdown), utf8_bytes=len(markdown.encode("utf-8"))),
        warnings=list(document.warnings), status=status, exportable=reason is None, reason=reason,
        suggestions=suggestions,
        changes=Changes(removed_by_cleanup=[x.id for x in blocks if x.id in removed],
                        excluded_by_selection=[x.id for x in blocks if x.id in selected_out],
                        excluded_warnings=excluded_warnings),
        tokens=token_report,
        section_sizes=section_sizes, page_sizes=page_sizes,
    )
