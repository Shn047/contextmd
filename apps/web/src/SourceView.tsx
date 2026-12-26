import { useEffect, useRef, useState } from 'react'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import type { Block, DocumentModel } from './api'
import { openPdf } from './pdf'

function blockSummary(b: Block): string {
  if (b.kind === 'table') return `Table, ${b.rows.length} rows: ${b.rows[0].filter(Boolean).join(', ')}`
  return b.text
}

const KIND_LABEL: Record<Block['kind'], string> = {
  heading: 'Heading',
  paragraph: 'Paragraph',
  list_item: 'List item',
  code: 'Code',
  table: 'Table',
  placeholder: 'Needs review',
}

/** The original document: PDF pages drawn by pdf.js, or the list of Word body elements. */
export function SourceView({
  file,
  document,
  page,
  onPage,
  activeBlock,
  leftOut,
}: {
  file: File
  document: DocumentModel
  page: number
  onPage: (page: number) => void
  activeBlock: string | null
  leftOut: Set<string>
}) {
  if (document.format === 'docx') return <DocxOutline document={document} activeBlock={activeBlock} leftOut={leftOut} />
  // A new file gets a new viewer (fresh state) through the key.
  return (
    <PdfSource
      key={`${file.name}:${file.size}:${file.lastModified}`}
      file={file}
      document={document}
      page={page}
      onPage={onPage}
      activeBlock={activeBlock}
    />
  )
}

function PdfSource({
  file,
  document,
  page,
  onPage,
  activeBlock,
}: {
  file: File
  document: DocumentModel
  page: number
  onPage: (page: number) => void
  activeBlock: string | null
}) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    let cancelled = false
    let task: Awaited<ReturnType<typeof openPdf>> | null = null
    openPdf(file)
      .then((t) => {
        task = t
        if (cancelled) t.destroy()
        return t.promise
      })
      .then((p) => !cancelled && setPdf(p))
      .catch(() => !cancelled && setError(true))
    return () => {
      cancelled = true
      task?.destroy()
    }
  }, [file])

  const total = document.page_count ?? 0
  const block = document.blocks.find((b) => b.id === activeBlock)
  const highlight = block && block.source.kind === 'pdf' && block.source.page === page ? block.source.bbox : null

  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2">
        <button
          type="button"
          disabled={page <= 1}
          onClick={() => onPage(page - 1)}
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-sm hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-blue-700 disabled:opacity-40"
        >
          Previous
        </button>
        <p className="text-sm text-slate-700" data-testid="source-page" aria-live="polite">
          Page {page} of {total}
        </p>
        <button
          type="button"
          disabled={page >= total}
          onClick={() => onPage(page + 1)}
          className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-sm hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-blue-700 disabled:opacity-40"
        >
          Next
        </button>
      </div>
      {error ? (
        <p className="rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-700">
          The page preview could not be drawn. The extracted text on the right is not affected.
        </p>
      ) : (
        <PdfPage pdf={pdf} page={page} size={document.pages[page - 1]} highlight={highlight} />
      )}
    </div>
  )
}

function PdfPage({
  pdf,
  page,
  size,
  highlight,
}: {
  pdf: PDFDocumentProxy | null
  page: number
  size: { width: number; height: number }
  highlight: [number, number, number, number] | null
}) {
  const wrap = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const el = wrap.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!pdf || !width || !canvas.current) return
    let cancelled = false
    let task: { cancel: () => void; promise: Promise<void> } | null = null
    pdf.getPage(page).then((p) => {
      if (cancelled || !canvas.current) return
      const ratio = window.devicePixelRatio || 1
      const viewport = p.getViewport({ scale: (width / p.getViewport({ scale: 1 }).width) * ratio })
      canvas.current.width = Math.floor(viewport.width)
      canvas.current.height = Math.floor(viewport.height)
      task = p.render({ canvas: canvas.current, viewport })
      task.promise.catch(() => {}) // cancelled when the page changes
    })
    return () => {
      cancelled = true
      task?.cancel()
    }
  }, [pdf, page, width])

  const scale = width / size.width
  return (
    <div ref={wrap} className="relative w-full overflow-hidden rounded-md border border-slate-300 bg-white" style={{ aspectRatio: `${size.width} / ${size.height}` }}>
      <canvas ref={canvas} role="img" aria-label={`Page ${page} of the original document`} className="block h-full w-full" />
      {highlight && width > 0 && (
        <div
          data-testid="source-highlight"
          className="pointer-events-none absolute rounded-sm bg-amber-300/30 outline-2 outline-amber-600"
          style={{
            left: highlight[0] * scale - 3,
            top: highlight[1] * scale - 3,
            width: (highlight[2] - highlight[0]) * scale + 6,
            height: (highlight[3] - highlight[1]) * scale + 6,
          }}
        />
      )}
      {!pdf && <p className="absolute inset-0 grid place-items-center text-sm text-slate-500">Drawing page…</p>}
    </div>
  )
}

function DocxOutline({ document, activeBlock, leftOut }: { document: DocumentModel; activeBlock: string | null; leftOut: Set<string> }) {
  const list = useRef<HTMLOListElement>(null)
  useEffect(() => {
    if (!activeBlock) return
    const box = list.current
    const el = box?.querySelector<HTMLElement>(`[data-block="${activeBlock}"]`)
    if (box && el) box.scrollTo({ top: el.offsetTop - box.clientHeight / 2 })
  }, [activeBlock])

  return (
    <div>
      <p className="mb-2 text-sm text-slate-600">
        Word files have no fixed pages, so the original is shown as its body elements in order.
      </p>
      <ol ref={list} className="relative max-h-[70vh] space-y-1 overflow-auto rounded-md border border-slate-200 bg-white p-2 text-sm">
        {document.blocks.map((b) => (
          <li
            key={b.id}
            data-block={b.id}
            className={`rounded px-2 py-1 ${b.id === activeBlock ? 'bg-amber-100 outline-2 outline-amber-600' : ''} ${leftOut.has(b.id) ? 'text-slate-400' : ''}`}
          >
            <span className="text-slate-500">
              {KIND_LABEL[b.kind]}
              {b.kind === 'heading' ? ` ${b.level}` : ''}
              {leftOut.has(b.id) ? ', left out' : ''}:{' '}
            </span>
            <span className={b.kind === 'heading' ? 'font-semibold' : ''}>{blockSummary(b)}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}
