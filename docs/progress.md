# Progress

## Milestone 1: one PDF end to end — done (2026-12-26)
- Document model (versioned, one class per block kind, validated references),
  PDF adapter (words → lines → paragraphs, margin lines marked), single
  Markdown serializer, render shared by both routes, `/api/health`,
  `/api/convert`, `/api/render`, structured errors, upload size counted from
  real bytes, temp files in a generated directory removed on every outcome.
- Web: drop zone and file picker, raw Markdown, copy, UTF-8 download,
  stale-request cancelling, error and offline messages.
- Commands and results:
  - `uv run pytest -q` → 33 passed
  - `npm --prefix apps/web run lint` → clean; `run build` → built
  - `cd apps/web && npx playwright test` → 2 passed (real services, installed Chrome)
  - Mutation: download with `trimEnd()` → the byte-comparison test fails.

## Milestone 2: structure and gaps — done (2026-12-26)
- PDF: headings (D12), ruled tables with values once (D13), scanned / blank /
  mixed / two-column pages (D14), placeholders in reading order, margin lines
  outside any section.
- Word: python-docx adapter (D16), archive checks and legacy/encrypted
  detection (D17).
- `render` status and export lock (D15); the page shows status, warnings with
  their page, and disables export when no text was recovered.
- 11 generated fixtures, byte-identical across two generations.
- Commands and results:
  - `uv run pytest -q` → 52 passed
  - `npm --prefix apps/web run lint` → clean; `run build` → built
  - `cd apps/web && npx playwright test` → 5 passed, run twice
  - Mutations, each caught: keep words inside tables (1 failure), no scan
    detection (4 failures), heading ratio 9.0 (1 failure).
  - Layout checked at 390, 600, 800, 1024, 1440 px: no horizontal overflow.
- Found and fixed while testing: the column rule (D14), placeholder ID order,
  running headers inheriting a section, trailing spaces from Word becoming a
  Markdown line break, bullet and numbered lists merging into one list, and
  a whole-file warning shown as "Page 1".
- Not yet covered: a PDF table with merged cells (`TABLE_STRUCTURE_UNCERTAIN`).

## Milestone 3: review and control — done (2026-12-26)
- Server: cleanup suggestions (D19), sections and pages (D20), A/B/C tokens
  with cl100k_base from a local cache (D21), block spans (D23), budget,
  warnings marked when their content is left out.
- Screen: Try sample (the real demo file through the normal upload route),
  review panel (warnings, cleanup with the affected lines, sections, pages,
  tokens, budget), original page drawn by pdf.js with the block highlighted,
  Word element list, Markdown and Preview tabs, tabs below 1280 px, Reset
  choices and Clear document, stale-response protection (D22).
- New fixtures: `repeated-body.pdf`, `sections.docx` (13 in total).
- Demo numbers (real, cl100k_base): A = 214, cleanup −64 (B = 150),
  leaving out the introduction −38 (C = 112).
- Commands and results:
  - `uv run pytest -q` → 85 passed
  - `npm --prefix apps/web run lint` → clean; `run build` → built
  - `cd apps/web && npx playwright test` → 13 passed, three runs in a row
  - Mutations: body text as cleanup candidate, no counter normalisation,
    sections including margins, double attribution, characters/4 instead
    of tokens: all caught (the last two only after adding tests). Stale
    guard: caught when both layers are removed.
  - Layout at 390, 600, 768, 1024, 1440: no horizontal overflow; zero
    requests to other servers.
- Found and fixed while testing: misleading "footer Page 1" label for page
  numbers, a "Set" button whose name also matched "Reset choices", the whole
  window scrolling when a warning was clicked.
- User feedback: the token section showed the calculation (A, B, C, A − B)
  instead of the answer. Now titled "Export size": the final count first,
  one sentence comparing it with all recovered text, then what removed
  tokens, in plain words; the budget behind a "Set a token budget" link;
  the encoding name in the note. A/B/C remain the internal names (D21).

## Milestone 4: reliability and evidence — done (2026-12-26)
- Safety: parse in a separate process with a time limit (D25), request
  guard for Host, Origin and byte limits (D28), page limit, output limit,
  generic error handler, offline proof with an audit hook (D29), preview
  note that conversion does not make content safe to follow.
- Fixes from measurement: two-column reading order (D26), Word tracked
  insertions (D27), per-page memory released.
- New fixtures: two-column (distinct sentences), two-column-aligned,
  long.pdf (90 pages), unsafe.docx, a tracked deletion in hard.docx (16 total).
- Benchmark vs pypdf 7.4.2 and MarkItDown 0.1.10 on 15 documents, network
  blocked: `benchmarks/README.md`, `benchmarks/results/latest.{json,md}`.
- CI workflow `.github/workflows/ci.yml`: written and YAML-checked, **not yet
  run on GitHub** (no push from here). A fresh copy of the repo passed
  `make setup` and `make check` (102 passed, 0 skipped).
- Commands and results:
  - `uv run pytest -q` → 102 passed
  - `npm --prefix apps/web run lint` → clean; `run build` → built
  - `cd apps/web && npx playwright test` → 16 passed
  - `make benchmark` → all tools ran; results committed
  - Mutations caught: no kill on timeout, no Origin check, no streamed byte
    count, no Content-Length check, network guard disabled, image override
    removed from the preview. Not isolated by a test: the backup kill after
    a normal finish (D25).
- Found and fixed while testing: upload bytes written to disk before the
  size check (D28); a timeout test that passed without killing anything
  (needed a genuinely slow file); benchmark scoring errors (values that
  occur twice in the source, Markdown links); three wrong numbers in the
  first draft of the benchmark README.
- Not done: no licence chosen; CI unverified until pushed.
- User feedback: the token budget blended in. It is the only number with a
  target, so it now shows as a meter ("112 of 120 tokens", green with what
  is left, red with how much over), with Change and Remove; the input only
  appears while editing. Browser test extended (over, raised, removed).
- User feedback: changing sections meant scrolling between the checkboxes
  and the budget. Now a summary bar (file, tokens, budget state, Copy,
  Download) stays pinned at the top while scrolling, and each section and
  page shows its own token size, computed by the server after cleanup.
  Leaving a section out saves within 3 tokens of its size (the joining blank
  lines); tested on the server and in the browser. Sizes sit beside the
  checkbox label, not inside it, so a screen reader still hears "Page 3".
- On wide screens the Original and Markdown columns are pinned below the
  summary bar, so the text change is visible while the panel scrolls (test
  fails when the pinning is removed). Counts now: pytest 104, Playwright 18.
