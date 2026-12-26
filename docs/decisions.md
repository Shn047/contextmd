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

## D18. Choices are sets applied to the original blocks, on the server
**Decision.** `/api/render` takes `excluded` (block IDs; a heading ID leaves
out its section), `excluded_pages`, `approved_cleanup` and an optional
`budget`. The result is rebuilt from the untouched blocks every time:
R = blocks of approved cleanup, S = selection minus R, B = all − R,
C = B − S. Cleanup suggestions are recomputed on the server and an ID it did
not offer is rejected (422).
**Why on the server.** One implementation of the rules, tested in Python; the
browser only sends IDs. Sets make the result independent of click order
(`test_choices_are_order_independent_and_reset_is_byte_identical` tries all
6 orders), and a change cannot be applied twice.
**Detail.** A block that is both a cleanup line and on an excluded page is
counted under cleanup only, so A − B and B − C never count it twice
(found by a mutation that the first test suite missed).

## D19. Repeated-margin cleanup
**Decision.** PDFs with ≥ 3 pages; candidates are only margin lines (top or
bottom 10%), grouped by position and a comparison key: whitespace collapsed,
and lines that are only a page counter (`3`, `Page 3`, `3 of 12`, `- 3 -`)
compared with digits replaced. Suggested when the group is on ≥ 3 pages and
≥ 60% of all pages. Off by default; the original text is never edited.
**Trade-off.** A header that contains a page number inside longer text
("Report, page 3") is not grouped. That keeps the rule from merging lines
that only look alike; it is a known miss.
**Evidence.** The repeated-body fixture has the same sentence mid-page on 4
pages: it survives every cleanup. Turning off the margin-only rule or the
counter normalisation fails tests.

## D20. Sections stop at the next heading of the same or higher rank, and skip margins
**Decision.** Leaving out a heading leaves out every following body block up
to the next heading with level ≤ its own. Margin lines are never part of a
section. IDs, not heading text, identify sections (two "Method" headings in
`sections.docx` are independent).
**Why skip margins.** Otherwise leaving out the introduction would remove the
page-1 footer and page-2 header too, mixing selection with cleanup and making
B − C wrong.

## D21. Tokens: cl100k_base from a local cache, or "unavailable"
**Decision.** `make tokenizer` downloads the vocabulary once through tiktoken
into `.cache/tiktoken` (tiktoken checks its SHA-256). At request time the app
checks that the cached file exists and matches the checksum before asking
tiktoken for the encoding, so a missing file gives "Token count unavailable"
instead of a network call or a characters/4 estimate.
`encode_ordinary` counts strings such as `<|endoftext|>` as text.
**Alternatives.** Calling `tiktoken.get_encoding` directly downloads on a
cache miss (network during conversion). Copying the vocabulary into the repo
adds 1.6 MB and a licence question.
**Evidence.** A test replaces tiktoken's downloader with a failure and removes
the cache: render still works and reports unavailable. A test compares counts
with the reference tokenizer on Thai, Chinese and table text where
characters/4 gives a different number (the first test, "hello world" = 2, was
also satisfied by characters/4; caught by mutation).
**Limit.** The counts measure this Markdown under one encoding. They say
nothing about the cost of uploading a PDF to a model or another provider's
tokenizer; the screen says so.

## D22. Stale responses: cancel the old request and accept only the newest
**Decision.** Each render gets a sequence number; the previous request is
aborted; a response is applied only if its number is still the newest and the
same document is open. While a render is pending, export is disabled.
**Evidence.** `a delayed render response never overwrites newer choices`
delays the first request by 1.5 s in the test. Removing both guards fails the
test; removing either one alone does not, because the other still protects.
The browser test therefore proves the pair, not each layer.

## D23. Positions of blocks in the output use UTF-16 offsets
**Decision.** The render result includes `spans` (block ID, start, end) so
the browser can highlight a block in the exact string it received. Offsets
are UTF-16 code units, JavaScript's string unit; Python's code-point offsets
would drift after characters such as emoji. Tested with Thai, Chinese and a
character outside the Basic Multilingual Plane.

## D24. PDF preview: pdf.js with local assets only
**Decision.** pdf.js (loaded only when a PDF is shown) with fonts, CMaps and
image decoders served by our own Vite plugin. Its bundled JavaScript engine
for PDF scripts (`quickjs-eval.wasm`) is not served at all.
**Evidence.** The browser tests record every request: zero requests leave
`127.0.0.1:5173` during the demo scenario.
**Preview safety.** react-markdown with raw HTML skipped, images replaced by
their alt text (no remote loading), links only for http(s) and mailto. Full
unsafe-content tests are Milestone 4.

## D25. Each parse runs in a separate process with a time limit
**Decision.** `parse_isolated` starts a fresh `spawn` process per file, reads
the result from a pipe with a deadline (60 s), and kills the process when the
deadline passes. The parent keeps the temporary file and deletes it whatever
happens; the child returns plain data that the parent validates again. At
most 2 parses run at once.
**Why a process.** A thread stuck inside a C extension cannot be stopped; a
process can, and its memory is released when it ends.
**Cost.** About 0.04 s to start the process and 0.23 s to import the parsers
(measured), so about 0.3 s per upload.
**Memory.** `RLIMIT_AS` is set where the OS allows it (Linux). macOS raises
`ValueError: current limit exceeds maximum limit`, so on macOS only the time
limit applies. Documented, not hidden.
**Evidence.** With the limit at 0.5 s, the 90-page fixture (3.8 s to parse)
returns 504 in under 2 s, leaves no child process and no temporary folder,
and the next upload works. Removing the kill makes the test fail. The final
kill after a normal finish is a backup that the test cannot isolate.

## D26. Two-column pages: find the gutter, then read left before right
**Decision.** On each page, look in the middle 40% for an empty vertical
strip at least 10 pt wide that at most 2% of the words cross, with at least
5 lines on each side. If found: split lines that span the gutter, order
blocks by band (between full-width lines and tables), then left column, then
right column, and only join lines into a paragraph when they overlap
horizontally. The page is always flagged `MULTI_COLUMN`.
**What it replaced.** The Milestone 2 rule looked for wide gaps inside
lines. A fixture with 24 distinct sentences showed it failing two ways:
rows not aligned → right order lost and no warning; rows aligned → warning,
but 0 of 24 sentences intact. After: 24/24 in order for both
(benchmark, before/after scored with the same code).
**Limits.** Tested on two layouts. Three columns, sidebars and figures that
cross the gutter are untested.

## D27. Word tracked changes are read as if accepted
**Decision.** For paragraphs containing `w:ins`, text is read from the XML,
skipping anything inside `w:del` / `w:moveFrom`. The `TRACKED_CHANGES` warning
says so.
**Why.** python-docx's `paragraph.text` silently dropped inserted text (the
benchmark's only missing fact for ContextMD). "Accepted" matches what a
reader of the finished document expects; the warning covers the other case.
**Evidence.** `hard.docx` now has both an insertion (kept once) and a
deletion (absent).

## D28. Request guard outside FastAPI
**Decision.** An ASGI wrapper (`Guard`) checks the Host header (127.0.0.1,
localhost, [::1]), refuses foreign `Origin` headers, refuses a declared
`Content-Length` over the limit, and counts bytes as they arrive for
requests without one. Limits: upload 20 MiB plus form overhead, render JSON
64 MiB, anything else 64 KiB; render output 50 MiB.
**Why outside.** FastAPI parses a multipart upload into its own temporary
file before the route runs. The Milestone 1 byte count in the route stopped
processing but not the disk write. Found while reading the code for this
milestone.
**Evidence.** Each check has a test, and each test fails when its check is
removed.

## D29. Offline proof with an audit hook
**Decision.** `CONTEXTMD_BLOCK_NETWORK=1` installs `sys.addaudithook` in the
server and in each parse process, rejecting `socket.connect` and
`getaddrinfo` for non-loopback addresses. A test converts every fixture under
the hook; the benchmark runs all four tools under it.
**Alternatives.** Turning off Wi-Fi (not repeatable), a firewall rule (needs
admin rights). The hook is repeatable in CI and also catches DNS lookups.

## Handoff: parser choice, weakest case, cleanup trade-off, keeping the PDF
- **Parser choice.** pdfplumber for PDFs because the structure rules need
  per-character positions and fonts plus ruled-table detection; python-docx
  for Word because it exposes the body in order with styles and numbering.
  Cost: pdfplumber is about 25 times slower than pypdf on plain text
  (3.3 s vs 0.14 s for 90 pages), almost all inside pdfplumber's object model.
- **Weakest observed case.** Multi-column layout. It produced the worst
  measured result in the project (0 of 24 sentences intact before D26) and
  remains a heuristic. Second: anything that is only an image (no OCR).
- **Cleanup trade-off.** Margin-only, page-share thresholds and exact
  matching (apart from page counters) mean some real headers are missed
  (headers with a date or chapter name that changes). In return, body text
  is never removed: the repeated-body fixture keeps all 4 copies. A missed
  header costs a few tokens; a deleted sentence costs correctness.
- **When to keep the original PDF.** When layout carries meaning (forms,
  charts, diagrams, complex tables), when the page is scanned, when someone
  must check exact formatting or signatures, or when the model accepts PDFs
  directly and reads images. Markdown is better for long text-heavy
  documents where removing noise and choosing sections matters.
