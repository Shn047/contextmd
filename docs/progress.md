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
- Next: Milestone 3 — review screen, cleanup suggestions, section selection,
  token counts.
