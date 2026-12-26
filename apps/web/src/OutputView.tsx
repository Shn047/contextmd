import { useEffect, useRef, type ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { RenderResult } from './api'

/** The exact Markdown string from the API, with the active block marked. Its text content equals render.markdown. */
export function RawMarkdown({ render, activeBlock }: { render: RenderResult; activeBlock: string | null }) {
  const pre = useRef<HTMLPreElement>(null)
  useEffect(() => {
    if (!activeBlock) return
    // Scroll only inside the box; scrollIntoView would also move the whole page.
    const box = pre.current
    const el = box?.querySelector<HTMLElement>(`[data-block="${activeBlock}"]`)
    if (box && el) box.scrollTo({ top: el.offsetTop - box.clientHeight / 2 })
  }, [activeBlock, render])

  const parts: ReactNode[] = []
  let pos = 0
  for (const s of render.spans) {
    if (s.start > pos) parts.push(render.markdown.slice(pos, s.start))
    parts.push(
      <span
        key={s.block_id}
        data-block={s.block_id}
        aria-current={s.block_id === activeBlock ? 'location' : undefined}
        className={s.block_id === activeBlock ? 'rounded-sm bg-amber-100 outline-2 outline-amber-600' : ''}
      >
        {render.markdown.slice(s.start, s.end)}
      </span>,
    )
    pos = s.end
  }
  if (pos < render.markdown.length) parts.push(render.markdown.slice(pos))

  return (
    <pre
      ref={pre}
      data-testid="markdown"
      tabIndex={0}
      aria-label="Markdown output"
      className="relative max-h-[70vh] overflow-auto rounded-md border border-slate-200 bg-white p-4 font-mono text-sm leading-relaxed whitespace-pre-wrap focus-visible:outline-2 focus-visible:outline-blue-700"
    >
      {parts}
    </pre>
  )
}

// Document text is untrusted: no raw HTML, no images (they would load from remote servers),
// and links only with web or mail schemes. Anything else is shown as plain text.
const SAFE_URL = /^(https?:|mailto:)/i

const components: Components = {
  a: ({ href, children }) =>
    href && SAFE_URL.test(href) ? (
      <a href={href} target="_blank" rel="noopener noreferrer nofollow" className="text-blue-800 underline">
        {children}
      </a>
    ) : (
      <span>{children}</span>
    ),
  img: ({ alt }) => <span className="text-slate-500">[image: {alt || 'no description'}]</span>,
}

export function Preview({ markdown }: { markdown: string }) {
  return (
    <div
      data-testid="preview"
      className="prose-preview max-h-[70vh] overflow-auto rounded-md border border-slate-200 bg-white p-4 text-[15px] leading-relaxed"
    >
      <Markdown remarkPlugins={[remarkGfm]} skipHtml components={components} urlTransform={(url) => (SAFE_URL.test(url) ? url : '')}>
        {markdown}
      </Markdown>
    </div>
  )
}
