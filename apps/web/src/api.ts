// Types mirror the Python models (apps/api/app/core/model.py and render.py).
// The browser never builds Markdown itself: it always shows the string the API returned.

export type PdfSource = { kind: 'pdf'; page: number; bbox: [number, number, number, number] }
export type DocxSource = { kind: 'docx'; element: number }

type BlockBase = { id: string; source: PdfSource | DocxSource; heading_path: string[]; region: 'body' | 'margin' }
export type Block =
  | (BlockBase & { kind: 'heading'; text: string; level: number })
  | (BlockBase & { kind: 'paragraph' | 'code' | 'placeholder'; text: string })
  | (BlockBase & { kind: 'list_item'; text: string; level: number; ordered: boolean })
  | (BlockBase & { kind: 'table'; rows: string[][]; header_rows: number; header_inferred: boolean })

export type ExtractionWarning = {
  code: string
  severity: 'info' | 'warning' | 'error'
  location: { page: number | null; element: number | null }
  block_ids: string[]
  reason: string
  action: string
}

export type DocumentModel = {
  schema_version: 1
  display_name: string
  format: 'pdf' | 'docx'
  parser: { name: string; version: string }
  page_count: number | null
  pages: { width: number; height: number }[]
  blocks: Block[]
  warnings: ExtractionWarning[]
}

export type CleanupSuggestion = {
  id: string
  kind: 'repeated_margin'
  position: 'top' | 'bottom'
  text: string
  pages: number[]
  block_ids: string[]
}

export type TokenReport = {
  encoding: string
  available: boolean
  all_blocks: number | null
  after_cleanup: number | null
  final: number | null
  cleanup_change: number | null
  selection_change: number | null
  reduction_percent: number | null
  budget: number | null
  over_budget: number | null
}

export type RenderResult = {
  markdown: string
  spans: { block_id: string; start: number; end: number }[]
  counts: { blocks_total: number; blocks_included: number; characters: number; utf8_bytes: number }
  warnings: ExtractionWarning[]
  status: 'no_issues_detected' | 'needs_review' | 'no_text'
  exportable: boolean
  reason: string | null
  suggestions: CleanupSuggestion[]
  changes: { removed_by_cleanup: string[]; excluded_by_selection: string[]; excluded_warnings: number[] }
  tokens: TokenReport
  // Each section's / page's own tokens after cleanup: about what leaving it out saves. Empty without a tokenizer.
  section_sizes: { heading_id: string; tokens: number }[]
  page_sizes: { page: number; tokens: number }[]
}

export type Choices = {
  excluded: string[]
  excluded_pages: number[]
  approved_cleanup: string[]
  budget: number | null
}

export const NO_CHOICES: Choices = { excluded: [], excluded_pages: [], approved_cleanup: [], budget: null }

export type ApiError = { code: string; message: string; action: string }

export class ApiFailure extends Error {
  detail: ApiError
  constructor(detail: ApiError) {
    super(detail.message)
    this.detail = detail
  }
}

const CONVERT_TIMEOUT_MS = 90_000 // the server stops parsing at 60 s; this covers upload and response

async function call<T>(url: string, init: RequestInit, timeoutMs: number): Promise<T> {
  const timeout = AbortSignal.timeout(timeoutMs)
  const signal = init.signal ? AbortSignal.any([init.signal, timeout]) : timeout
  let response: Response
  try {
    response = await fetch(url, { ...init, signal })
  } catch (err) {
    if (timeout.aborted) {
      throw new ApiFailure({
        code: 'REQUEST_TIMEOUT',
        message: 'The conversion took too long.',
        action: 'Try a smaller file, or split the document.',
      })
    }
    if ((err as Error).name === 'AbortError') throw err
    throw new ApiFailure({
      code: 'SERVICE_OFFLINE',
      message: 'The local conversion service is not reachable.',
      action: 'Start it with "make dev", then try again.',
    })
  }
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiFailure(body?.error ?? { code: `HTTP_${response.status}`, message: 'The request failed.', action: 'Try again.' })
  }
  return body as T
}

export function convert(file: File, signal: AbortSignal) {
  const form = new FormData()
  form.append('file', file)
  return call<{ document: DocumentModel; render: RenderResult }>('/api/convert', { method: 'POST', body: form, signal }, CONVERT_TIMEOUT_MS)
}

export function renderChoices(document: DocumentModel, choices: Choices, signal: AbortSignal) {
  return call<RenderResult>(
    '/api/render',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ document, ...choices, encoding: 'cl100k_base' }),
      signal,
    },
    30_000,
  )
}
