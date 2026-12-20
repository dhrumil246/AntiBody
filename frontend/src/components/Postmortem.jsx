import { useEffect, useState } from 'react'
import { motion, AnimatePresence } from 'motion/react'
import { fetchPostmortem } from '../lib/api.js'

// Minimal markdown for the postmortem: headings, paragraphs, lists, tables, diff blocks,
// **bold**, `code`, _italic_ and [links](url). The text comes from our own server.

function inline(text) {
  const parts = []
  // italic may wrap code spans, and an underscore inside a word (gift_cards) is not italic
  const re = /(\*\*[^*]+\*\*|`[^`]+`|(?<!\w)_(?:[^_`]|`[^`]*`)+_(?!\w)|\[[^\]]+\]\([^)]+\))/g
  let last = 0
  let m
  let i = 0
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parts.push(text.slice(last, m.index))
    const t = m[0]
    if (t.startsWith('**')) parts.push(<strong key={i++} className="font-bold text-ink">{t.slice(2, -2)}</strong>)
    else if (t.startsWith('`')) parts.push(<code key={i++} className="rounded bg-ground px-1 py-px font-mono text-[0.9em] text-teal">{t.slice(1, -1)}</code>)
    else if (t.startsWith('[')) {
      const [, label, href] = /\[([^\]]+)\]\(([^)]+)\)/.exec(t)
      parts.push(
        <a key={i++} href={href} target="_blank" rel="noreferrer" className="text-teal underline underline-offset-4">
          {label}
        </a>,
      )
    } else parts.push(<em key={i++} className="text-mute">{inline(t.slice(1, -1))}</em>)
    last = m.index + t.length
  }
  if (last < text.length) parts.push(text.slice(last))
  return parts
}

export function Markdown({ text }) {
  const lines = String(text || '').replace(/\r\n/g, '\n').split('\n')
  const out = []
  for (let i = 0; i < lines.length; i++) {
    const ln = lines[i]
    if (ln.startsWith('```')) {
      const code = []
      i++
      while (i < lines.length && !lines[i].startsWith('```')) code.push(lines[i++])
      out.push(
        <pre key={out.length} className="my-3 overflow-x-auto rounded-xl bg-ground p-3 font-mono text-[12px] leading-5">
          {code.map((c, j) => (
            <div
              key={j}
              className={
                c.startsWith('+') && !c.startsWith('+++')
                  ? 'text-good'
                  : c.startsWith('-') && !c.startsWith('---')
                    ? 'text-coral'
                    : c.startsWith('@@')
                      ? 'text-mute'
                      : 'text-ink/80'
              }
            >
              {c || ' '}
            </div>
          ))}
        </pre>,
      )
    } else if (ln.startsWith('|')) {
      const rows = []
      while (i < lines.length && lines[i].startsWith('|')) rows.push(lines[i++])
      i--
      const cells = (r) => r.slice(1, -1).split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, '|'))
      const [head, , ...body] = rows
      out.push(
        <div key={out.length} className="my-3 overflow-x-auto">
          <table className="w-full border-collapse text-left text-[12.5px]">
            <thead>
              <tr>
                {cells(head).map((c, j) => (
                  <th key={j} className="border-b border-line px-2 py-1.5 font-bold text-mute">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((r, j) => (
                <tr key={j} className="border-b border-line/50">
                  {cells(r).map((c, k) => (
                    <td key={k} className={`px-2 py-1.5 align-top ${c === 'pass' || c === 'winner' ? 'text-good' : c.startsWith('failed') ? 'text-coral' : 'text-ink/85'}`}>
                      {inline(c)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      )
    } else if (ln.startsWith('# ')) {
      out.push(<h2 key={out.length} className="font-display text-2xl font-bold tracking-tight">{inline(ln.slice(2))}</h2>)
    } else if (ln.startsWith('## ')) {
      out.push(<h3 key={out.length} className="mt-6 font-display text-base font-bold text-ink">{ln.slice(3)}</h3>)
    } else if (ln.startsWith('- ')) {
      const items = []
      while (i < lines.length && lines[i].startsWith('- ')) items.push(lines[i++].slice(2))
      i--
      out.push(
        <ul key={out.length} className="my-2 list-disc space-y-1 pl-5 text-[13.5px] leading-relaxed text-ink/85 marker:text-mute">
          {items.map((it, j) => (
            <li key={j}>{inline(it)}</li>
          ))}
        </ul>,
      )
    } else if (ln === '---') {
      out.push(<hr key={out.length} className="my-5 border-line" />)
    } else if (ln.trim()) {
      out.push(<p key={out.length} className="my-2 text-[13.5px] leading-relaxed text-ink/85">{inline(ln)}</p>)
    }
  }
  return <div>{out}</div>
}

export default function PostmortemPanel({ incidentId, open, onClose, pr }) {
  const [text, setText] = useState('')
  const [error, setError] = useState(null)
  useEffect(() => {
    if (!open || !incidentId) return
    let cancel = false
    setText('')
    setError(null)
    fetchPostmortem(incidentId)
      .then((t) => !cancel && setText(t))
      .catch((e) => !cancel && setError(String(e.message || e)))
    return () => {
      cancel = true
    }
  }, [open, incidentId])

  useEffect(() => {
    if (!open) return
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex justify-end" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <button aria-label="Close postmortem" className="absolute inset-0 bg-ground/70 backdrop-blur-sm" onClick={onClose} />
          <motion.aside
            role="dialog"
            aria-label="Incident postmortem"
            initial={{ x: 60, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            exit={{ x: 60, opacity: 0 }}
            transition={{ duration: 0.32, ease: [0.22, 1, 0.36, 1] }}
            data-lenis-prevent
            className="relative h-full w-full max-w-2xl overflow-y-auto border-l border-line bg-panel px-6 py-6 sm:px-8"
          >
            <div className="mb-5 flex items-center justify-between gap-3">
              <span className="text-sm text-mute">Postmortem · written from evidence, no model call</span>
              <div className="flex items-center gap-2">
                {pr?.url && (
                  <a href={pr.url} target="_blank" rel="noreferrer" className="rounded-lg border border-good/50 bg-good/10 px-3 py-1.5 text-xs font-bold text-good transition hover:bg-good/20">
                    Open {pr.kind === 'issue' ? 'issue' : 'pull request'}
                  </a>
                )}
                <button onClick={onClose} className="rounded-lg border border-line px-3 py-1.5 text-xs text-mute transition hover:text-ink">
                  Close
                </button>
              </div>
            </div>
            {error && <div className="text-sm text-coral">{error}</div>}
            {!text && !error && <div className="text-sm text-mute">Loading…</div>}
            {text && <Markdown text={text} />}
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
