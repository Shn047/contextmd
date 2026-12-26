# Engineering decisions

Each entry: the decision, why, the alternatives, and what it costs. Evidence is
linked to tests or measurements in this repository; nothing here is claimed
without a check.

## D1. Vite + React + TypeScript instead of Next.js
**Decision.** The UI is a Vite single-page app; FastAPI is the only server.
**Why.** The app is one local screen that talks to a local API. Next.js adds
server rendering, routing and a second server runtime that this app would not use.
**Alternatives.** Next.js (the brief's suggestion): more framework surface, two
servers to secure and bind to loopback. Server-rendered HTML (like a Jinja
page): too little interactivity for selections, previews and request cancelling.
**Cost.** No Next.js on the CV from this project; React and TypeScript remain.

## D2. Stateless API: the browser holds the document and sends it back to render
**Decision.** `/api/convert` parses once and returns the full document model.
`/api/render` receives the document plus choices and rebuilds the output.
**Why.** No server memory, sessions or expiry to manage; a restart loses nothing.
**Alternatives.** Server-side cache keyed by a document ID: smaller requests,
but needs eviction, size limits per user and clean-up on crash.
**Cost.** The server cannot trust what it receives, so every render request is
fully validated: block shapes, unique IDs, references, source kinds and page
numbers (`Document._consistent`, `RenderRequest._references`). Tests:
`test_render_rejects_bad_references`, `test_render_rejects_a_tampered_document`.
Request size will be bounded separately in Milestone 4.

## D3. Escape only structural Markdown
**Decision.** Escape a line only if Markdown would read it as a heading, quote,
list, fence or rule; escape pipes in table cells. Leave inline `*` and `_` alone.
**Why.** The output is for an LLM. Escaping every special character adds tokens
and noise; most inline characters do not change the meaning of the text.
**Alternatives.** Full CommonMark escaping (exact rendering, noisy text); no
escaping (a line "1. Results" in body text would become a list).
**Cost.** The rendered preview may show `*word*` in italics. The raw text is
unchanged. Tests: `test_only_structural_markers_are_escaped`.

## D4. Raw blocks are immutable; choices are separate
**Decision.** Exclusions (and, later, approved cleanup) are lists of block IDs;
every render starts again from the original blocks.
**Why.** Reset is exact by construction, choices are order-independent, and no
change can be applied twice. Test: `test_render_rebuilds_from_blocks_and_reset_is_exact`.

## D5. One Python project at the root
**Decision.** API, fixture generators and (later) benchmarks share one `uv`
project; comparison tools will live in a separate dependency group.
**Why.** One lockfile and one environment. **Cost.** The API package is imported
via `pythonpath = ["apps/api"]` rather than installed.

## D6. Block IDs from position: `p{page}-b{n}`
**Decision.** IDs are page number plus order on the page, e.g. `p002-b004`.
**Why.** Stable for the same file and parser version, readable in logs and
warnings. **Cost.** IDs change if the parser's grouping changes, which is why the
parser version is stored in every document.

## D7. Margin lines are kept, only marked
**Decision.** Lines in the top and bottom 10% of a page are separate blocks with
`region: "margin"`. They are never dropped by the parser.
**Why.** Removing running headers is a cleanup choice the user must see and
approve (Milestone 3), not a silent parser behaviour.

## D8. Errors are values with a code, a message and an action
**Decision.** `ConversionError(status, code, message, action)`; 413 size, 415
format, 422 malformed / encrypted / empty / invalid request. No stack traces.
**Evidence.** pdfplumber wraps pdfminer errors in `PdfminerException`; the first
version did not unwrap it and a malformed PDF crashed the request. Found by
`test_bad_inputs_get_a_helpful_error_and_no_stack_trace`, then fixed.

## D9. Format is detected from content, not the file name
**Decision.** A PDF must start with `%PDF-`. Test: a ZIP named `fake.pdf` is 415.

## D10. Expected test values come from the generator's input
**Decision.** Fixtures are built by ReportLab from fixed strings; the expected
JSON is written from those strings. ReportLab `invariant=True` makes the bytes
reproducible (same MD5 across runs, checked 2026-12-26).
**Why.** If expectations came from the parser, a parser bug would become the
expected answer.

## D11. Node from `.nvmrc`, not the system default
**Decision.** Node 26.15.1 (current LTS) pinned in `.nvmrc`; the user's global
default was left at 22.0.0. Vite 8 needs ≥22.12 and pdf.js ≥22.13.
npm 11 blocks install scripts by default; the only blocked one is `fsevents`
(optional macOS file watcher), left blocked.

## D12. Heading detection: relative font size, short, not a sentence
**Decision.** A paragraph is a heading if its median font size is ≥ 1.15 × the
document's body size (median per character), it has ≤ 120 characters and ≤ 2
lines, and it does not end in `.`, `,`, `;` or `:`. Levels are ranked by size,
largest = level 1, capped at 3.
**Alternatives.** Bold alone (body text is often bold for emphasis); the PDF
outline/bookmarks (most generated PDFs have none); a trained layout model
(heavy, not explainable in an interview).
**Trade-off.** It misses headings that use the body size and only bold. That
is the cheaper error: a missed heading still appears as text; a false
heading would split sections wrongly in Milestone 3.
**Evidence.** Raising the ratio to 9.0 makes `test_headings_are_detected_with_paths` fail.

## D13. Ruled tables only; their words are removed from the text
**Decision.** pdfplumber `find_tables()` (drawn lines) with ≥ 2 rows and ≥ 2
columns. Words whose centre lies inside a table box are dropped from the
paragraph text, so each value appears once. The header row is "real" only if
every character in it is bold; otherwise a guess (`header_inferred`) needs a
non-numeric filled first row and a number below it. `None` cells (merged or
unplaceable) raise `TABLE_STRUCTURE_UNCERTAIN`.
**Alternatives.** Text-alignment tables (`text` strategy): far more false
tables in ordinary paragraphs. Camelot/Tabula: Java or Ghostscript dependency.
**Evidence.** Disabling the word removal makes the exactly-once test fail.
**Not yet tested.** `TABLE_STRUCTURE_UNCERTAIN` has no fixture yet (ReportLab
merged cells); it is on the Milestone 4 list.

## D14. Page states: scanned, blank, mixed, two columns
**Decision.** Per page, count body characters (text + table cells):
- < 40 characters and images cover ≥ 3 % → `POSSIBLE_SCAN` + an inline
  placeholder block where the content would be.
- < 40 characters and no images → `BLANK_PAGE` (info, no placeholder).
- text present and images cover ≥ 15 % → `IMAGES_NOT_EXTRACTED`.
- ≥ 5 body lines with a gap ≥ 18 pt near the middle → `MULTI_COLUMN`.
- no body text anywhere → `NO_TEXT_RECOVERED` (error, whole file).
**Why a count of lines, not a share.** First version: "≥ 40 % of lines".
The two-column fixture had only 7 of 47 lines (15 %) joined across columns,
because pdfplumber puts side-by-side lines in one line only when their tops
match. A share depends on how many lines happen to align; an absolute count
of clearly split lines did not fire on any single-column fixture.
**Limits.** OCR is not done (explicit in the warning). A two-column page whose
rows never align is not detected.

## D15. Status is never "complete"
**Decision.** `render` returns `status` = `no_issues_detected` |
`needs_review` | `no_text`, plus `exportable` and a `reason`. A file with
`NO_TEXT_RECOVERED` cannot be copied or downloaded. "No issues detected" means
only that the checks found nothing.
**Why.** The brief's core promise: a scanned file must never look like a
successful conversion. Tested in the API and in the browser.

## D16. Word: block order from the body, element indexes instead of pages
**Decision.** python-docx `iter_inner_content()` gives paragraphs and tables in
body order. Styles: `Heading 1–6`/`Title` → headings; numbering (`numPr`,
looked up in `numbering.xml` to tell bullet from number) or `List …` styles →
list items; otherwise paragraphs. Hyperlink text is kept. Merged cells keep
their value once (`MERGED_CELLS`), nested tables are flattened into the cell
(`NESTED_TABLE`), tracked changes and pictures raise whole-file warnings.
`page_count` is `null`.
**Why no pages.** Word pages depend on fonts, printer and window size; a page
number would be invented.
**Known gap.** Text in a tracked insertion (`w:ins`) is not in
`paragraph.text`, so it is dropped. That is why `TRACKED_CHANGES` tells the
user to accept changes first.

## D17. Word archives are checked before opening
**Decision.** `detect.py` reads the ZIP directory only: ≤ 2 000 entries, no
absolute or `..` paths, no encrypted entries, sum of uncompressed sizes
≤ 100 MiB, and `[Content_Types].xml` + `word/document.xml` must exist. The
old binary container (magic `D0CF11E0`) is told apart: `WordDocument` stream →
`LEGACY_DOC` ("Save As .docx"), `EncryptionInfo` stream → `DOCX_ENCRYPTED`.
**Evidence.** A 50 KB document compressed to < 2 KB is refused when the limit
is set to 10 KB (`test_archive_that_expands_too_much_is_rejected_before_parsing`).
**Limit.** The declared sizes in a ZIP can lie; Milestone 4 adds the parse
subprocess with a memory and time limit as the second line of defence.
