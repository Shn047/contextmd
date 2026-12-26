import { useRef, useState } from 'react'
import { ApiFailure, convert, type ApiError, type DocumentModel, type ExtractionWarning, type RenderResult } from './api'

type State =
  | { kind: 'idle' }
  | { kind: 'processing'; name: string }
  | { kind: 'failed'; error: ApiError }
  | { kind: 'ready'; document: DocumentModel; render: RenderResult }

const STATUS = {
  no_issues_detected: { label: 'No issues detected', className: 'border-green-700 bg-green-50 text-green-900' },
  needs_review: { label: 'Needs review', className: 'border-amber-600 bg-amber-50 text-amber-900' },
  no_text: { label: 'No text recovered', className: 'border-red-700 bg-red-50 text-red-900' },
} as const

function where(w: ExtractionWarning) {
  if (w.location.page != null) return `Page ${w.location.page}`
  if (w.location.element != null) return 'Document'
  return 'Whole file'
}

function markdownFileName(displayName: string) {
  return displayName.replace(/\.[^.]+$/, '') + '.md'
}

export default function App() {
  const [state, setState] = useState<State>({ kind: 'idle' })
  const [copied, setCopied] = useState(false)
  const inFlight = useRef<AbortController | null>(null)
  const input = useRef<HTMLInputElement>(null)

  async function open(file: File) {
    inFlight.current?.abort() // a newer file always wins over an older request
    const controller = new AbortController()
    inFlight.current = controller
    setCopied(false)
    setState({ kind: 'processing', name: file.name })
    try {
      const result = await convert(file, controller.signal)
      if (inFlight.current === controller) setState({ kind: 'ready', ...result })
    } catch (err) {
      if ((err as Error).name === 'AbortError' || inFlight.current !== controller) return
      const error = err instanceof ApiFailure ? err.detail : { code: 'UNEXPECTED', message: 'Something went wrong.', action: 'Try again.' }
      setState({ kind: 'failed', error })
    }
  }

  function download(markdown: string, name: string) {
    // The same string that is shown is downloaded; Blob encodes it as UTF-8.
    const url = URL.createObjectURL(new Blob([markdown], { type: 'text/markdown;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = markdownFileName(name)
    a.click()
    URL.revokeObjectURL(url)
  }

  async function copy(markdown: string) {
    await navigator.clipboard.writeText(markdown)
    setCopied(true)
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-baseline gap-x-3 px-6 py-4">
          <h1 className="text-lg font-semibold">ContextMD</h1>
          <p className="text-sm text-slate-500">PDF and Word to Markdown for LLMs, processed on this computer</p>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-6 py-8">
        <section
          aria-label="Choose a document"
          className="rounded-lg border-2 border-dashed border-slate-300 bg-white p-8 text-center"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault()
            const file = e.dataTransfer.files[0]
            if (file) open(file)
          }}
        >
          <p className="font-medium">Drop a PDF or Word file here, or</p>
          <button
            type="button"
            className="mt-3 rounded-md bg-blue-700 px-4 py-2 font-medium text-white hover:bg-blue-800 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
            onClick={() => input.current?.click()}
          >
            Choose a file
          </button>
          <input
            ref={input}
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            className="sr-only"
            aria-label="PDF or Word file"
            data-testid="file-input"
            onChange={(e) => {
              const file = e.target.files?.[0]
              if (file) open(file)
              e.target.value = '' // choosing the same file again still triggers a conversion
            }}
          />
          <p className="mt-3 text-sm text-slate-500">
            PDF or .docx, up to 20 MiB. The file is converted by a service on this computer and is not uploaded anywhere else.
          </p>
        </section>

        <div aria-live="polite" className="mt-6">
          {state.kind === 'processing' && <p className="text-slate-600">Converting {state.name}…</p>}
          {state.kind === 'failed' && (
            <div role="alert" className="rounded-md border-l-4 border-red-700 bg-red-50 p-4">
              <p className="font-semibold text-red-800">{state.error.message}</p>
              <p className="text-red-800">{state.error.action}</p>
            </div>
          )}
        </div>

        {state.kind === 'ready' && (
          <section aria-label="Result" className="mt-2">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold" data-testid="doc-name">{state.document.display_name}</h2>
                <p className="text-sm text-slate-500">
                  {state.document.page_count != null && `${state.document.page_count} page${state.document.page_count === 1 ? '' : 's'} · `}
                  {state.render.counts.blocks_included} blocks · {state.render.counts.characters.toLocaleString()} characters
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={!state.render.exportable}
                  onClick={() => copy(state.render.markdown)}
                  className="rounded-md border border-slate-300 bg-white px-3 py-1.5 font-medium hover:bg-slate-100 focus-visible:outline-3 focus-visible:outline-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {copied ? 'Copied' : 'Copy Markdown'}
                </button>
                <button
                  type="button"
                  disabled={!state.render.exportable}
                  onClick={() => download(state.render.markdown, state.document.display_name)}
                  className="rounded-md bg-blue-700 px-3 py-1.5 font-medium text-white hover:bg-blue-800 focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-blue-700 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-blue-700"
                >
                  Download .md
                </button>
              </div>
            </div>
            <div data-testid="status" className={`mt-4 rounded-md border-l-4 p-3 ${STATUS[state.render.status].className}`}>
              <p className="font-semibold">{STATUS[state.render.status].label}</p>
              {state.render.reason && <p>{state.render.reason}</p>}
              {state.render.status === 'no_issues_detected' && (
                <p className="text-sm">No problems were found by the checks. Still compare important content with the original.</p>
              )}
            </div>
            {state.render.warnings.length > 0 && (
              <ul aria-label="Warnings" data-testid="warnings" className="mt-3 space-y-2">
                {state.render.warnings.map((w, i) => (
                  <li key={i} className="rounded-md border border-slate-200 bg-white p-3 text-sm">
                    <p>
                      <span className="font-semibold">{where(w)}</span>{where(w) && ': '}
                      {w.reason}
                    </p>
                    <p className="text-slate-600">{w.action}</p>
                  </li>
                ))}
              </ul>
            )}
            <pre
              data-testid="markdown"
              className="mt-4 max-h-[70vh] overflow-auto whitespace-pre-wrap rounded-lg border border-slate-200 bg-white p-4 font-mono text-sm leading-relaxed"
            >
              {state.render.markdown}
            </pre>
          </section>
        )}
      </main>
    </div>
  )
}
