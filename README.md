# ContextMD

A local web app that converts PDF and Word (.docx) files into Markdown for use
with LLMs, and shows what the conversion may have lost. It flags scanned
pages, two-column layouts and Word features it cannot represent, keeps the
source location of every block, offers reversible removal of repeated
headers and page numbers, lets you leave out sections or pages, and counts
tokens before and after each change. Copy and download use exactly the string
you reviewed.

![The review screen: a pinned summary with the token budget, a warning for a scanned page, the original page with the missing region highlighted, cleanup and section choices, and the Markdown output](docs/screenshot.png)

## Try it

Needs Python 3.12 with [uv](https://docs.astral.sh/uv/), and Node 22.13 or
newer (the repo pins 26.15.1 in `.nvmrc`).

```bash
nvm use            # or any Node >= 22.13
make setup         # locked Python and Node dependencies, plus the tokenizer file (needs internet once)
make dev           # API on 127.0.0.1:8000, web app on http://127.0.0.1:5173
```

Open http://127.0.0.1:5173 and click **Try sample**. The sample is a
generated four-page report: a running header on every page, a results table
on page 2, a paragraph that exists only as an image on page 3, and a
conclusion on page 4.

1. The status says **Needs review**, and the table appears once.
2. Click the page 3 warning: the original opens on page 3 with the missing
   region highlighted, and the placeholder is marked in the Markdown.
3. Approve the header and page-number cleanup, and clear **Introduction**.
   Each section and page shows its size in tokens beforehand; the export size
   shows each change separately (214 → 150 → 112 tokens).
4. Set a token budget of 120: the bar pinned at the top shows "8 to spare"
   while you scroll, next to Copy and Download.
5. Copy or download. **Reset choices** returns the original output byte for byte.

## Commands

| Command | What it does |
| --- | --- |
| `make setup` | Install locked dependencies and download the `cl100k_base` vocabulary to `.cache/` |
| `make dev` | Generate fixtures, run the API and the web app |
| `make check` | Backend tests (pytest), frontend lint (oxlint), type check and production build |
| `make e2e` | Browser tests (Playwright) against the real services |
| `make benchmark` | Compare with pypdf and MarkItDown, network blocked; writes `benchmarks/results/` |
| `make offline-check` | Run the API with all non-local network access blocked |
| `make fixtures` | Regenerate the 16 synthetic test documents |

## Supported input and limits

| | |
| --- | --- |
| Formats | PDF with selectable text; Word `.docx`. Detected from the file's bytes, not its name. |
| Refused with an explanation | Encrypted PDF or Word, old `.doc` (save as `.docx`), other formats |
| Upload | 20 MiB (`CONTEXTMD_MAX_UPLOAD_MB`) |
| PDF pages | 100 (`CONTEXTMD_MAX_PAGES`) |
| Word archive | 100 MiB expanded, 2,000 entries, no unsafe paths |
| Parse time | 60 s per file (`CONTEXTMD_PARSE_TIMEOUT_S`), then the parse process is stopped |
| Render request / output | 64 MiB / 50 MiB |

## How it works

```
browser (React, Vite)  ──/api──▶  FastAPI on 127.0.0.1:8000
  pdf.js page view                  Guard: Host, Origin, byte limits
  review panel                      detect format from bytes, check ZIP directory
  Markdown / Preview                parse in a separate process (time limit) ──▶ Document
                                    render(Document, choices) ──▶ Markdown, warnings, tokens
```

- **One document model.** Both parsers produce the same immutable blocks
  (heading, paragraph, list item, table, placeholder), each with a stable ID
  and a source: page and position for PDFs, element index for Word.
- **Choices are IDs.** Cleanup and selection are sets of block IDs applied
  to the original blocks on every render, so order does not matter and reset
  is exact. The server recomputes cleanup suggestions rather than trusting
  the browser.
- **One serializer.** The preview, the counts, the clipboard, the download
  and the benchmark all use the same Markdown string from the API.
- **Stateless API.** Nothing is stored between requests. The upload is
  written to a generated temporary folder and deleted when the request ends.

Decisions, alternatives and evidence: [`docs/decisions.md`](docs/decisions.md).
Milestone log with commands and results: [`docs/progress.md`](docs/progress.md).

## Privacy boundaries

- Both services listen on `127.0.0.1` only. The API refuses other host names
  (DNS rebinding) and requests from other websites' origins.
- Conversion makes no network requests. Tests prove it: every fixture is
  converted with a Python audit hook that rejects any non-local connection or
  DNS lookup, and the browser tests record zero requests leaving the app.
  pdf.js fonts, character maps and decoders are served by the app itself;
  pdf.js's engine for scripts inside PDFs is not shipped.
- Downloads happen only during setup: Python and npm packages, the tokenizer
  vocabulary (`make setup`), and Playwright's browser in CI.
- Document text is never logged; errors log only an exception type.
  Responses are `no-store`.
- The preview treats documents as untrusted: no raw HTML, no images loaded
  from anywhere, only http(s) and mailto links. Text that reads like an
  instruction to an AI is shown as text; converting a document does not make
  its content safe to follow.
- This is a local tool, not a hardened hosted service. The parse memory
  limit (`RLIMIT_AS`) works on Linux; macOS does not allow it, so there only
  the time limit applies.

## Limitations

- No OCR. Scanned pages are flagged and replaced by a placeholder, never guessed.
- PDF tables are found only when they have drawn lines. Tables made from
  aligned text stay as paragraphs.
- Headings in PDFs are inferred from font size; bold body-size headings are missed.
- Two-column pages are read left then right and always flagged for review.
  Three columns, sidebars and figures across the gutter are not tested.
- Word: headers, footers, text boxes, comments and footnotes are not read;
  hyperlinks keep their visible text but not the address; tracked changes
  are read as if accepted (and flagged); pictures are flagged, not described.
- Token counts use one encoding (`cl100k_base`) on the Markdown text. They
  are not the cost of uploading the original file to a model, the full
  request, or another provider's tokenizer.

**Keep the original PDF** when layout carries meaning (forms, charts,
diagrams, scanned pages, complex tables), when someone must verify
signatures or exact formatting, or when the model you use accepts PDFs
directly and reads the images too. Markdown helps most for long, text-heavy
documents where you want to remove noise and choose what the model sees.

## Benchmark

On 15 generated documents ([details](benchmarks/README.md)), ContextMD,
pypdf and MarkItDown recovered every expected fact on every file they could
open. The differences are elsewhere: MarkItDown interleaved both two-column
layouts; on a scanned PDF the other tools returned empty text silently,
while ContextMD flagged both pages and disabled export (12 of 12 expected
warnings, 0 false alarms); approved cleanup removed all 4 running headers
without touching repeated body text. ContextMD is slower than pypdf
(3.3 s vs 0.14 s for 90 pages) because it reads character positions and
fonts. The fixtures are synthetic, so these are not claims about real-world
documents.

## Tests

`make check` runs 104 backend tests; `make e2e` runs 18 browser tests. They
cover the demo scenario, exact table values, scanned/blank/mixed pages, two
column order, Word structure, cleanup and selection in every order, token
counts against the reference tokenizer, stale responses, hostile content,
size and time limits, recovery after errors, and offline operation. Key
protections were checked by breaking them on purpose and confirming a test
fails (see `docs/progress.md`).

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Node ... is too old` | `nvm use` (or install Node 22.13+) |
| Port 8000 or 5173 in use | Stop the other process, or an older `make dev` still running |
| "Token count unavailable" | `make tokenizer` once with internet access |
| "The local conversion service is not reachable" | Start the API: `make dev` (or `make api`) |
| "The sample file is not available" | `make fixtures`, then reload |
| Browser tests cannot find Chrome | `cd apps/web && npx playwright install chromium`, then run with `CI=1` |
