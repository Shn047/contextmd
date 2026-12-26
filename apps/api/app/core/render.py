"""Rebuild the output from the original blocks plus the user's choices. Used by both API routes."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.markdown import to_markdown
from app.core.model import BlockId, Document, ExtractionWarning


class RenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document: Document
    excluded: Annotated[list[BlockId], Field(max_length=50_000)] = []

    @model_validator(mode="after")
    def _references(self):
        if len(self.excluded) != len(set(self.excluded)):
            raise ValueError("excluded block IDs must be unique")
        known = {b.id for b in self.document.blocks}
        unknown = [i for i in self.excluded if i not in known]
        if unknown:
            raise ValueError(f"excluded IDs not in the document: {unknown[:5]}")
        return self


class Counts(BaseModel):
    blocks_total: int
    blocks_included: int
    characters: int
    utf8_bytes: int


class RenderResult(BaseModel):
    markdown: str
    counts: Counts
    warnings: list[ExtractionWarning]
    # Never "complete": the parser returning is not proof that nothing was lost.
    status: Literal["no_issues_detected", "needs_review", "no_text"]
    exportable: bool
    reason: str | None = None  # why export is disabled, when it is


def status_of(document: Document) -> str:
    codes = {w.code for w in document.warnings}
    if "NO_TEXT_RECOVERED" in codes:
        return "no_text"
    if any(w.severity in ("warning", "error") for w in document.warnings):
        return "needs_review"
    return "no_issues_detected"


def render(document: Document, excluded: list[str] | None = None) -> RenderResult:
    skip = set(excluded or ())
    included = [b for b in document.blocks if b.id not in skip]
    markdown = to_markdown(included)
    status = status_of(document)
    reason = None
    if status == "no_text":
        reason = "No readable text was recovered, so there is nothing reliable to export."
    elif not markdown:
        reason = "Nothing is selected."
    return RenderResult(
        markdown=markdown,
        counts=Counts(blocks_total=len(document.blocks), blocks_included=len(included),
                      characters=len(markdown), utf8_bytes=len(markdown.encode("utf-8"))),
        warnings=list(document.warnings),
        status=status, exportable=reason is None, reason=reason,
    )
