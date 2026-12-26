import { useState, type ReactNode } from 'react'
import type { Block, Choices, DocumentModel, ExtractionWarning, RenderResult } from './api'

const WARNING_TITLE: Record<string, string> = {
  POSSIBLE_SCAN: 'Possibly scanned page',
  NO_TEXT_RECOVERED: 'No text recovered',
  BLANK_PAGE: 'Blank page',
  IMAGES_NOT_EXTRACTED: 'Images not converted',
  MULTI_COLUMN: 'Possible two-column layout',
  TABLE_STRUCTURE_UNCERTAIN: 'Table structure uncertain',
  MERGED_CELLS: 'Merged table cells',
  NESTED_TABLE: 'Table inside a table',
  TRACKED_CHANGES: 'Tracked changes',
}

function where(w: ExtractionWarning, document: DocumentModel) {
  if (w.location.page != null) return `Page ${w.location.page}`
  if (w.location.element != null) {
    const block = document.blocks.find((b) => b.source.kind === 'docx' && b.source.element === w.location.element)
    return block?.kind === 'table' ? 'Table' : 'Document'
  }
  return 'Whole file'
}

function pageRange(pages: number[]) {
  const contiguous = pages.every((p, i) => i === 0 || p === pages[i - 1] + 1)
  return contiguous && pages.length > 2 ? `pages ${pages[0]}–${pages[pages.length - 1]}` : `pages ${pages.join(', ')}`
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-t border-slate-200 pt-4 first:border-t-0 first:pt-0">
      <h3 className="mb-2 text-base font-semibold">{title}</h3>
      {children}
    </section>
  )
}

const num = (n: number) => n.toLocaleString()
function change(n: number) {
  if (n > 0) return `−${num(n)}`
  if (n < 0) return `+${num(-n)} (larger)`
  return 'None'
}

function comparedWithAll(all: number, final: number) {
  if (final === all) return 'Nothing removed yet.'
  const pct = Math.round((Math.abs(all - final) / all) * 100)
  const share = pct === 0 ? 'Less than 1%' : `${pct}%`
  return `${share} ${final < all ? 'smaller' : 'larger'} than all recovered text (${num(all)}).`
}

export function ReviewPanel({
  document,
  render,
  choices,
  onChoices,
  onWarning,
  onBlock,
  activeWarning,
}: {
  document: DocumentModel
  render: RenderResult
  choices: Choices
  onChoices: (next: Choices) => void
  onWarning: (index: number) => void
  onBlock: (block: Block) => void
  activeWarning: number | null
}) {
  const leftOutBySelection = new Set(render.changes.excluded_by_selection)
  const headings = document.blocks.filter((b): b is Extract<Block, { kind: 'heading' }> => b.kind === 'heading')
  const [budgetText, setBudgetText] = useState(choices.budget ? String(choices.budget) : '')
  const [editingBudget, setEditingBudget] = useState(false)
  const sectionSize = new Map(render.section_sizes.map((x) => [x.heading_id, x.tokens]))
  const pageSize = new Map(render.page_sizes.map((x) => [x.page, x.tokens]))

  const link =
    'rounded-sm text-sm font-medium text-blue-800 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700'

  function saveBudget(text: string) {
    const n = Number.parseInt(text, 10)
    setEditingBudget(false)
    onChoices({ ...choices, budget: Number.isFinite(n) && n > 0 ? n : null })
  }

  // The budget is the only number with a target, so it is shown as a meter: "will this fit?" at a glance.
  function budgetBlock() {
    const t = render.tokens
    if (editingBudget) {
      return (
        <form
          className="mt-4 flex items-end gap-2 text-sm"
          onSubmit={(e) => {
            e.preventDefault()
            saveBudget(budgetText)
          }}
        >
          <label className="flex-1">
            Token budget
            <input
              autoFocus
              inputMode="numeric"
              value={budgetText}
              onChange={(e) => setBudgetText(e.target.value.replace(/[^0-9]/g, ''))}
              className="mt-1 block w-full rounded-md border border-slate-300 px-2 py-1 focus-visible:outline-2 focus-visible:outline-blue-700"
            />
          </label>
          <button type="submit" className="rounded-md bg-blue-700 px-3 py-1 font-medium text-white hover:bg-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700">
            Set budget
          </button>
          <button type="button" onClick={() => setEditingBudget(false)} className="rounded-md border border-slate-300 bg-white px-3 py-1 font-medium hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-blue-700">
            Cancel
          </button>
        </form>
      )
    }
    if (t.budget === null) {
      return (
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1">
          <button
            type="button"
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700"
            onClick={() => setEditingBudget(true)}
          >
            Set a token budget
          </button>
          <span className="text-sm text-slate-600">See whether the export fits a limit.</span>
        </div>
      )
    }
    const over = t.over_budget
    const share = t.final !== null ? Math.min(100, (t.final / t.budget) * 100) : 0
    return (
      <div className="mt-4 rounded-md border border-slate-200 p-3" data-testid="budget">
        <div className="flex items-baseline justify-between gap-2">
          <p className="text-sm font-semibold">Budget</p>
          <div className="flex gap-3">
            <button type="button" className={link} onClick={() => setEditingBudget(true)}>
              Change
            </button>
            <button
              type="button"
              className={link}
              onClick={() => {
                setBudgetText('')
                onChoices({ ...choices, budget: null })
              }}
            >
              Remove
            </button>
          </div>
        </div>
        {t.final === null ? (
          <p className="mt-1 text-sm">{num(t.budget)} tokens. It cannot be checked while the token count is unavailable.</p>
        ) : (
          <>
            <div
              role="meter"
              aria-label="Export size compared with the budget"
              aria-valuemin={0}
              aria-valuemax={t.budget}
              aria-valuenow={Math.min(t.final, t.budget)}
              aria-valuetext={`${num(t.final)} of ${num(t.budget)} tokens${over !== null ? `, ${num(over)} over` : ''}`}
              className="mt-2 h-2 overflow-hidden rounded-full bg-slate-200"
            >
              <div className={`h-full ${over !== null ? 'bg-red-700' : 'bg-green-700'}`} style={{ width: `${share}%` }} />
            </div>
            <p className="mt-1.5 flex justify-between gap-2 text-sm tabular-nums">
              <span>
                {num(t.final)} of {num(t.budget)} tokens
              </span>
              {over !== null ? (
                <span className="font-semibold text-red-800">{num(over)} over</span>
              ) : (
                <span className="text-green-800">{num(t.budget - t.final)} to spare</span>
              )}
            </p>
            {over !== null && (
              <p className="mt-1 text-sm text-red-800" data-testid="over-budget">
                Leave out sections or pages to fit. Nothing is cut automatically.
              </p>
            )}
          </>
        )}
      </div>
    )
  }

  const toggle = <K extends 'excluded' | 'approved_cleanup' | 'excluded_pages'>(key: K, value: Choices[K][number], on: boolean) => {
    const current = choices[key] as (typeof value)[]
    const next = on ? [...current, value] : current.filter((v) => v !== value)
    onChoices({ ...choices, [key]: next })
  }

  const t = render.tokens
  return (
    <div className="space-y-4 rounded-md border border-slate-200 bg-white p-4" data-testid="review-panel">
      <Section title={`Warnings (${render.warnings.length})`}>
        {render.warnings.length === 0 ? (
          <p className="text-sm text-slate-600">The checks found nothing to flag.</p>
        ) : (
          <ul className="space-y-2" data-testid="warnings">
            {render.warnings.map((w, i) => {
              const excluded = render.changes.excluded_warnings.includes(i)
              return (
                <li key={i}>
                  <button
                    type="button"
                    onClick={() => onWarning(i)}
                    aria-pressed={activeWarning === i}
                    className={`w-full rounded-md border p-2.5 text-left text-sm hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-blue-700 ${
                      activeWarning === i ? 'border-amber-600 bg-amber-50' : 'border-slate-200'
                    }`}
                  >
                    <span className="block font-semibold">
                      {where(w, document)}: {WARNING_TITLE[w.code] ?? w.code}
                      <span className="font-normal text-slate-600"> ({w.severity === 'error' ? 'error' : w.severity === 'warning' ? 'needs review' : 'note'})</span>
                    </span>
                    <span className="block">{w.reason}</span>
                    <span className="block text-slate-600">{w.action}</span>
                    {excluded && <span className="mt-1 block text-slate-600">This content is left out of the export.</span>}
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </Section>

      {render.suggestions.length > 0 && (
        <Section title="Cleanup suggestions">
          <p className="mb-2 text-sm text-slate-600">Off until you approve them. The original text is never changed.</p>
          <ul className="space-y-3">
            {render.suggestions.map((s) => {
              const on = choices.approved_cleanup.includes(s.id)
              const lines = s.block_ids.map((id) => document.blocks.find((b) => b.id === id)!)
              const texts = lines.map((b) => ('text' in b ? b.text : ''))
              const place = s.position === 'top' ? 'header' : 'footer'
              // Lines only differ when they are page numbers grouped together ("Page 1" ... "Page 4").
              const label = texts.every((t) => t === s.text)
                ? `Remove repeated ${place} “${s.text}”`
                : `Remove page numbers in the ${place} (“${texts[0]}” to “${texts[texts.length - 1]}”)`
              return (
                <li key={s.id} className="text-sm">
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-1 size-4 accent-blue-700"
                      checked={on}
                      onChange={(e) => toggle('approved_cleanup', s.id, e.target.checked)}
                    />
                    <span>
                      {label}
                      <span className="block text-slate-600">
                        {pageRange(s.pages)}, {lines.length} lines
                      </span>
                    </span>
                  </label>
                  <details className="mt-1 ml-6">
                    <summary className="cursor-pointer text-slate-700 hover:text-slate-900">Show the lines</summary>
                    <ul className="mt-1 space-y-0.5">
                      {lines.map((b) => (
                        <li key={b.id}>
                          <button type="button" onClick={() => onBlock(b)} className="text-left hover:underline focus-visible:outline-2 focus-visible:outline-blue-700">
                            Page {b.source.kind === 'pdf' ? b.source.page : ''}:{' '}
                            <span className={on ? 'text-slate-500 line-through' : ''}>{'text' in b ? b.text : ''}</span>
                            {on ? ' (removed)' : ''}
                          </button>
                        </li>
                      ))}
                    </ul>
                  </details>
                </li>
              )
            })}
          </ul>
        </Section>
      )}

      {headings.length > 0 && (
        <Section title="Sections">
          <p className="mb-2 text-sm text-slate-600">
            Clearing a heading leaves out everything under it.
            {sectionSize.size > 0 && ' The number is its size in tokens: about what leaving it out saves.'}
          </p>
          <ul className="space-y-1 text-sm" data-testid="sections">
            {headings.map((h) => {
              const own = choices.excluded.includes(h.id)
              const inParent = !own && leftOutBySelection.has(h.id)
              return (
                <li key={h.id} className="flex items-start justify-between" style={{ paddingLeft: `${(h.level - 1) * 1}rem` }}>
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-0.5 size-4 accent-blue-700"
                      checked={!own && !inParent}
                      disabled={inParent}
                      onChange={(e) => toggle('excluded', h.id, !e.target.checked)}
                    />
                    <span className={inParent ? 'text-slate-500' : ''}>
                      {h.text}
                      {document.format === 'pdf' && h.source.kind === 'pdf' ? <span className="text-slate-500"> (page {h.source.page})</span> : null}
                      {inParent && <span className="text-slate-500"> (in a left-out section)</span>}
                    </span>
                  </label>
                  {sectionSize.has(h.id) && (
                    <span className="shrink-0 pl-2 text-slate-500 tabular-nums" aria-label={`${sectionSize.get(h.id)} tokens`}>
                      {num(sectionSize.get(h.id)!)}
                    </span>
                  )}
                </li>
              )
            })}
          </ul>
        </Section>
      )}

      {document.format === 'pdf' && (document.page_count ?? 0) > 1 && (
        <Section title="Pages">
          {pageSize.size > 0 && <p className="mb-2 text-sm text-slate-600">The number is the page's size in tokens.</p>}
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-x-4 gap-y-1 text-sm" data-testid="pages">
            {Array.from({ length: document.page_count ?? 0 }, (_, i) => i + 1).map((p) => (
              <li key={p} className="flex items-center gap-1.5">
                <label className="flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    className="size-4 accent-blue-700"
                    checked={!choices.excluded_pages.includes(p)}
                    onChange={(e) => toggle('excluded_pages', p, !e.target.checked)}
                  />
                  Page {p}
                </label>
                {pageSize.has(p) && (
                  <span className="text-slate-500 tabular-nums" aria-label={`${pageSize.get(p)} tokens`}>
                    {num(pageSize.get(p)!)}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="Export size">
        {!t.available ? (
          <p className="text-sm" data-testid="tokens-unavailable">
            Token count unavailable. Run <code>make tokenizer</code> once with an internet connection.
          </p>
        ) : (
          <div data-testid="tokens">
            <p className="text-2xl font-semibold tabular-nums">
              <span data-testid="final-tokens">{num(t.final!)}</span> <span className="text-base font-normal text-slate-700">tokens</span>
            </p>
            <p className="text-sm text-slate-700">{comparedWithAll(t.all_blocks!, t.final!)}</p>
            <dl className="mt-3 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 border-t border-slate-200 pt-3 text-sm tabular-nums">
              <dt>Header and page-number cleanup</dt>
              <dd className="text-right" data-testid="cleanup-change">{change(t.cleanup_change!)}</dd>
              <dt>Left-out sections and pages</dt>
              <dd className="text-right" data-testid="selection-change">{change(t.selection_change!)}</dd>
            </dl>
          </div>
        )}
        {budgetBlock()}
        <p className="mt-3 text-xs text-slate-600">
          Counted with the {t.encoding} tokenizer on this Markdown. It is not the cost of uploading the original file, the full
          request to a model, or another model's tokenizer.
        </p>
      </Section>
    </div>
  )
}
