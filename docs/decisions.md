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
