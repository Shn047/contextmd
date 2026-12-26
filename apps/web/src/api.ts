// Types mirror the Python document model (apps/api/app/core/model.py).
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
  blocks: Block[]
  warnings: ExtractionWarning[]
}

export type RenderResult = {
  markdown: string
  counts: { blocks_total: number; blocks_included: number; characters: number; utf8_bytes: number }
  warnings: ExtractionWarning[]
  status: 'no_issues_detected' | 'needs_review' | 'no_text'
  exportable: boolean
  reason: string | null
}

export type ApiError = { code: string; message: string; action: string }

export class ApiFailure extends Error {
  detail: ApiError
  constructor(detail: ApiError) {
    super(detail.message)
    this.detail = detail
  }
}

async function call<T>(url: string, init: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(url, init)
  } catch (err) {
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
  return call<{ document: DocumentModel; render: RenderResult }>('/api/convert', { method: 'POST', body: form, signal })
}
