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
- Next: Milestone 2 — headings, ruled tables, scan / mixed-page warnings,
  DOCX adapter.
