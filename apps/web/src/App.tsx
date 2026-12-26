import { useEffect, useRef, useState } from 'react'
import {
  ApiFailure,
  NO_CHOICES,
  convert,
  renderChoices,
  type ApiError,
  type Block,
  type Choices,
  type DocumentModel,
  type RenderResult,
} from './api'
import { Preview, RawMarkdown } from './OutputView'
import { ReviewPanel } from './ReviewPanel'
import { SourceView } from './SourceView'
import { Tabs } from './Tabs'

type Ready = {
  kind: 'ready'
  file: File
  document: DocumentModel
  render: RenderResult // always the result for `choices` once `pending` is false
  choices: Choices
  pending: boolean
  renderError: ApiError | null
}
type State = { kind: 'idle' } | { kind: 'processing'; name: string } | { kind: 'failed'; error: ApiError } | Ready

const STATUS = {
  no_issues_detected: { label: 'No issues detected', className: 'border-green-300 bg-green-50 text-green-900' },
  needs_review: { label: 'Needs review', className: 'border-amber-300 bg-amber-50 text-amber-900' },
  no_text: { label: 'No text recovered', className: 'border-red-300 bg-red-50 text-red-900' },
} as const

const button =
  'rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-white'
const primary =
  'rounded-md bg-blue-700 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700 disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-blue-700'

function markdownFileName(displayName: string) {
  return displayName.replace(/\.[^.]+$/, '') + '.md'
}

function useWide() {
  const query = '(min-width: 1280px)'
  const [wide, setWide] = useState(() => window.matchMedia(query).matches)
  useEffect(() => {
    const m = window.matchMedia(query)
    const on = () => setWide(m.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [])
  return wide
}

// One line in the pinned bar: the export size and, when a budget is set, how it compares.
function SummaryTokens({ tokens: t, pending }: { tokens: RenderResult['tokens']; pending: boolean }) {
  if (!t.available || t.final === null) return <p className="text-sm text-slate-600">Token count unavailable</p>
  const n = (x: number) => x.toLocaleString()
  return (
    <p className={`flex flex-wrap items-center gap-x-2 text-sm tabular-nums ${pending ? 'text-slate-500' : 'text-slate-700'}`} data-testid="summary-tokens">
      <span>
        <span className="font-semibold text-slate-900">{n(t.final)}</span> tokens
      </span>
      {t.budget !== null && (
        <>
          <span aria-hidden="true" className="hidden h-1.5 w-20 overflow-hidden rounded-full bg-slate-200 sm:block">
            <span
              className={`block h-full ${t.over_budget !== null ? 'bg-red-700' : 'bg-green-700'}`}
              style={{ width: `${Math.min(100, (t.final / t.budget) * 100)}%` }}
            />
          </span>
          {t.over_budget !== null ? (
            <span className="font-semibold text-red-800">{n(t.over_budget)} over {n(t.budget)}</span>
          ) : (
            <span className="text-green-800">{n(t.budget - t.final)} to spare</span>
          )}
        </>
      )}
    </p>
  )
}

// Sits just below the 61 px summary bar; if a view is taller than the screen, it scrolls on its own.
const pinnedColumn = 'sticky top-[4.5rem] min-w-0 self-start max-h-[calc(100vh-5.5rem)] overflow-auto'

export default function App() {
  const [state, setState] = useState<State>({ kind: 'idle' })
  const [copied, setCopied] = useState(false)
  const [announce, setAnnounce] = useState('')
  const [page, setPage] = useState(1)
  const [activeBlock, setActiveBlock] = useState<string | null>(null)
  const [activeWarning, setActiveWarning] = useState<number | null>(null)
  const [outputTab, setOutputTab] = useState<'markdown' | 'preview'>('markdown')
  const [narrowTab, setNarrowTab] = useState<'source' | 'markdown' | 'preview'>('markdown')
  const wide = useWide()

  const convertCall = useRef<AbortController | null>(null)
  const renderCall = useRef<AbortController | null>(null)
  const renderSeq = useRef(0) // only the newest render request may update the screen
  const input = useRef<HTMLInputElement>(null)

  function resetView() {
    setCopied(false)
    setPage(1)
    setActiveBlock(null)
    setActiveWarning(null)
  }

  async function open(file: File) {
    convertCall.current?.abort() // a newer file always wins over an older request
    renderCall.current?.abort()
    renderSeq.current++
    const controller = new AbortController()
    convertCall.current = controller
    resetView()
    setState({ kind: 'processing', name: file.name })
    try {
      const result = await convert(file, controller.signal)
      if (convertCall.current !== controller) return
      setState({ kind: 'ready', file, ...result, choices: NO_CHOICES, pending: false, renderError: null })
      setAnnounce(`Converted ${result.document.display_name}. ${STATUS[result.render.status].label}.`)
    } catch (err) {
      if ((err as Error).name === 'AbortError' || convertCall.current !== controller) return
      const error = err instanceof ApiFailure ? err.detail : { code: 'UNEXPECTED', message: 'Something went wrong.', action: 'Try again.' }
      setState({ kind: 'failed', error })
    }
  }

  async function trySample() {
    try {
      const response = await fetch('/samples/report.pdf')
      if (!response.ok) throw new Error('missing')
      await open(new File([await response.blob()], 'sample-report.pdf', { type: 'application/pdf' }))
    } catch {
      setState({
        kind: 'failed',
        error: { code: 'SAMPLE_MISSING', message: 'The sample file is not available.', action: 'Run "make fixtures", then reload the page.' },
      })
    }
  }

  function clearDocument() {
    convertCall.current?.abort()
    renderCall.current?.abort()
    renderSeq.current++
    resetView()
    setState({ kind: 'idle' })
  }

  async function applyChoices(choices: Choices) {
    if (state.kind !== 'ready') return
    const { document } = state
    renderCall.current?.abort()
    const controller = new AbortController()
    renderCall.current = controller
    const seq = ++renderSeq.current
    setCopied(false)
    setState({ ...state, choices, pending: true, renderError: null })
    try {
      const render = await renderChoices(document, choices, controller.signal)
      // Ignore a response for an older selection or a document that is no longer open.
      if (seq !== renderSeq.current) return
      setState((s) => (s.kind === 'ready' && s.document === document ? { ...s, render, pending: false } : s))
      setAnnounce(
        render.tokens.available ? `Output updated: ${render.tokens.final?.toLocaleString()} tokens.` : 'Output updated.',
      )
    } catch (err) {
      if ((err as Error).name === 'AbortError' || seq !== renderSeq.current) return
      const error = err instanceof ApiFailure ? err.detail : { code: 'UNEXPECTED', message: 'Something went wrong.', action: 'Try again.' }
      setState((s) => (s.kind === 'ready' && s.document === document ? { ...s, renderError: error } : s))
    }
  }

  function focusBlock(block: Block) {
    setActiveBlock(block.id)
    if (block.source.kind === 'pdf') setPage(block.source.page)
  }

  function onWarning(index: number) {
    if (state.kind !== 'ready') return
    const w = state.render.warnings[index]
    setActiveWarning(index)
    const block = state.document.blocks.find((b) => b.id === w.block_ids[0])
    setActiveBlock(block?.id ?? null)
    if (w.location.page != null) setPage(w.location.page)
    else if (block?.source.kind === 'pdf') setPage(block.source.page)
    if (!wide) setNarrowTab('source')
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
    setAnnounce('Markdown copied.')
  }

  const ready = state.kind === 'ready' ? state : null
  const canExport = !!ready && !ready.pending && !ready.renderError && ready.render.exportable
  const leftOut = new Set(ready ? [...ready.render.changes.removed_by_cleanup, ...ready.render.changes.excluded_by_selection] : [])
  const hasChoices =
    !!ready &&
    (ready.choices.excluded.length + ready.choices.excluded_pages.length + ready.choices.approved_cleanup.length > 0 ||
      ready.choices.budget !== null)

  const source = ready && (
    <SourceView file={ready.file} document={ready.document} page={page} onPage={setPage} activeBlock={activeBlock} leftOut={leftOut} />
  )
  const output = (tab: 'markdown' | 'preview') => (
    <>
      {outputBody(tab)}
      <p className="mt-2 text-xs text-slate-600">
        Text is shown exactly as it appears in the document, including any instructions written for an AI. Converting a
        document does not make its content safe to follow.
      </p>
    </>
  )
  const outputBody = (tab: 'markdown' | 'preview') =>
    ready &&
    (tab === 'markdown' ? (
      ready.render.markdown ? (
        <RawMarkdown render={ready.render} activeBlock={activeBlock} />
      ) : (
        <p className="rounded-md border border-slate-200 bg-white p-4 text-slate-700" data-testid="markdown-empty">
          {ready.render.reason ?? 'The output is empty.'}
        </p>
      )
    ) : (
      <Preview markdown={ready.render.markdown} />
    ))

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-baseline gap-x-3 px-4 py-3 sm:px-6">
          <h1 className="text-lg font-semibold">ContextMD</h1>
          <p className="text-sm text-slate-600">PDF and Word to Markdown for LLMs, processed on this computer</p>
        </div>
      </header>
      <p aria-live="polite" className="sr-only" data-testid="announcer">
        {announce}
      </p>

      <main className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6">
        {!ready && (
          <section
            aria-label="Choose a document"
            className="mx-auto max-w-3xl rounded-lg border-2 border-dashed border-slate-300 bg-white p-8 text-center"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault()
              const file = e.dataTransfer.files[0]
              if (file) open(file)
            }}
          >
            <p className="font-medium">Drop a PDF or Word file here, or</p>
            <div className="mt-3 flex flex-wrap justify-center gap-2">
              <button type="button" className={primary + ' px-4 py-2 text-base'} onClick={() => input.current?.click()}>
                Choose a file
              </button>
              <button type="button" className={button + ' px-4 py-2 text-base'} onClick={trySample}>
                Try sample
              </button>
            </div>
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
            <p className="mt-3 text-sm text-slate-600">
              PDF or .docx, up to 20 MiB and 100 pages. The file is converted by a service on this computer and is not uploaded
              anywhere else. The sample is a four-page report with a running header, a table and one scanned page.
            </p>
          </section>
        )}

        <div aria-live="polite" className="mx-auto mt-4 max-w-3xl empty:hidden">
          {state.kind === 'processing' && <p className="text-slate-700">Converting {state.name}…</p>}
          {state.kind === 'failed' && (
            <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-4">
              <p className="font-semibold text-red-800">{state.error.message}</p>
              <p className="text-red-800">{state.error.action}</p>
            </div>
          )}
        </div>

        {ready && (
          <section aria-label="Result">
            {/* Pinned while the page scrolls, so the effect of every choice in the panel stays in view. */}
            <div
              data-testid="summary-bar"
              className="sticky top-0 z-10 -mx-4 flex items-center justify-between gap-3 border-b border-slate-200 bg-slate-50 px-4 py-2 sm:-mx-6 sm:px-6"
            >
              <div className="min-w-0">
                <h2 className="truncate text-base font-semibold" data-testid="doc-name">
                  {ready.document.display_name}
                </h2>
                <SummaryTokens tokens={ready.render.tokens} pending={ready.pending} />
              </div>
              <div className="flex shrink-0 gap-2">
                <button type="button" className={button} disabled={!canExport} onClick={() => copy(ready.render.markdown)}>
                  {copied ? 'Copied' : <>Copy<span className="hidden sm:inline"> Markdown</span></>}
                </button>
                <button type="button" className={primary} disabled={!canExport} onClick={() => download(ready.render.markdown, ready.document.display_name)}>
                  Download<span className="hidden sm:inline"> .md</span>
                </button>
              </div>
            </div>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm text-slate-600">
                {ready.document.page_count != null &&
                  `${ready.document.page_count} page${ready.document.page_count === 1 ? '' : 's'} · `}
                {ready.render.counts.blocks_included} of {ready.render.counts.blocks_total} blocks ·{' '}
                {ready.render.counts.characters.toLocaleString()} characters
              </p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={button} disabled={!hasChoices} onClick={() => applyChoices(NO_CHOICES)}>
                  Reset choices
                </button>
                <button type="button" className={button} onClick={clearDocument}>
                  Clear document
                </button>
              </div>
            </div>

            <div data-testid="status" className={`mt-3 rounded-md border p-3 ${STATUS[ready.render.status].className}`}>
              <p className="font-semibold">{STATUS[ready.render.status].label}</p>
              {ready.render.status === 'needs_review' && <p>Some content may be missing or out of order. Check the warnings.</p>}
              {ready.render.status === 'no_issues_detected' && (
                <p className="text-sm">The checks found no problems. Still compare important content with the original.</p>
              )}
              {ready.render.reason && <p data-testid="export-reason">{ready.render.reason}</p>}
              {ready.pending && <p data-testid="updating">Updating the output… Export is paused until it matches your choices.</p>}
              {ready.renderError && (
                <p role="alert">
                  {ready.renderError.message} {ready.renderError.action}{' '}
                  <button type="button" className="underline" onClick={() => applyChoices(ready.choices)}>
                    Retry
                  </button>
                </p>
              )}
            </div>

            <div className="mt-4 grid gap-4 md:grid-cols-[300px_minmax(0,1fr)] xl:grid-cols-[320px_minmax(0,1fr)_minmax(0,1fr)]">
              <aside aria-label="Review" className="min-w-0">
                <ReviewPanel
                  key={ready.document.display_name + ready.file.lastModified}
                  document={ready.document}
                  render={ready.render}
                  choices={ready.choices}
                  onChoices={applyChoices}
                  onWarning={onWarning}
                  onBlock={focusBlock}
                  activeWarning={activeWarning}
                />
              </aside>
              {wide ? (
                <>
                  {/* Both views stay in view below the pinned bar while the review panel scrolls. */}
                  <div className={pinnedColumn} data-testid="pinned-source">
                    <h3 className="border-b border-slate-200 px-3 py-2 text-sm font-medium">Original</h3>
                    <div className="pt-3">{source}</div>
                  </div>
                  <div className={pinnedColumn} data-testid="pinned-output">
                    <Tabs
                      label="Output"
                      tabs={[
                        { id: 'markdown', label: 'Markdown' },
                        { id: 'preview', label: 'Preview' },
                      ]}
                      value={outputTab}
                      onChange={setOutputTab}
                    >
                      {output(outputTab)}
                    </Tabs>
                  </div>
                </>
              ) : (
                <div className="min-w-0">
                  <Tabs
                    label="Original and output"
                    tabs={[
                      { id: 'source', label: 'Original' },
                      { id: 'markdown', label: 'Markdown' },
                      { id: 'preview', label: 'Preview' },
                    ]}
                    value={narrowTab}
                    onChange={setNarrowTab}
                  >
                    {narrowTab === 'source' ? source : output(narrowTab)}
                  </Tabs>
                </div>
              )}
            </div>
          </section>
        )}
      </main>
    </div>
  )
}
