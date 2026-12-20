import { forwardRef, memo } from 'react'
import { TOKEN_CLASS, tokenizeLine } from '../lib/code.js'

export const ROW_H = 21

const KIND = {
  plain: { row: '', gutter: 'text-mute/50', mark: '' },
  bug: { row: 'bg-coral/12', gutter: 'text-coral', mark: 'bg-coral pulse-coral' },
  ghost: { row: 'bg-coral/6', gutter: 'text-coral/80', mark: '' },
  del: { row: 'bg-coral/8 opacity-70', gutter: 'text-coral/80', mark: '' },
  add: { row: 'bg-good/12', gutter: 'text-good', mark: 'bg-good' },
  pick: { row: 'bg-warn/12', gutter: 'text-warn', mark: 'bg-warn' },
  hover: { row: 'bg-teal/8', gutter: 'text-teal', mark: '' },
}

const Code = memo(function Code({ text, struck }) {
  return (
    <span className={struck ? 'line-through decoration-coral/70' : ''}>
      {tokenizeLine(text).map((tok, i) => (
        <span key={i} className={TOKEN_CLASS[tok.k]}>
          {tok.t}
        </span>
      ))}
    </span>
  )
})

/**
 * rows: [{ key, no, text, kind, sign, badge, badgeTone, clickable }]
 * Fixed row height so overlays (agent cursors) can be positioned by row index.
 */
const CodeRows = forwardRef(function CodeRows({ rows, onRowClick, onRowHover, children, className = '' }, ref) {
  return (
    <div ref={ref} className={`relative font-mono text-[12.5px] ${className}`}>
      {rows.map((r, idx) => {
        const k = KIND[r.kind] || KIND.plain
        const Tag = r.clickable ? 'button' : 'div'
        return (
          <Tag
            key={r.key}
            type={r.clickable ? 'button' : undefined}
            onClick={r.clickable ? () => onRowClick?.(r, idx) : undefined}
            onMouseEnter={onRowHover ? () => onRowHover(r, idx) : undefined}
            style={{ height: ROW_H }}
            className={`group flex w-full items-center text-left whitespace-pre transition-colors duration-300 ${k.row} ${
              r.clickable ? 'cursor-pointer hover:bg-teal/8 focus-visible:bg-teal/10 focus-visible:outline-none' : ''
            }`}
          >
            <span className={`relative flex h-full w-12 shrink-0 select-none items-center justify-end pr-3 tabular-nums ${r.newLine && r.kind === 'plain' ? 'text-teal/90' : k.gutter}`}>
              {k.mark && <span className={`absolute left-1.5 h-1.5 w-1.5 rounded-full ${k.mark}`} />}
              {r.sign || r.no}
            </span>
            <span className="min-w-0 flex-1 overflow-hidden text-ellipsis pr-3">
              <Code text={r.text} struck={r.kind === 'ghost' || r.kind === 'del'} />
            </span>
            {r.badge && (
              <span
                className={`mr-3 shrink-0 rounded-md px-1.5 py-px font-sans text-[10.5px] font-bold ${
                  r.badgeTone === 'good'
                    ? 'bg-good/15 text-good'
                    : r.badgeTone === 'warn'
                      ? 'bg-warn/15 text-warn'
                      : 'bg-coral/15 text-coral'
                }`}
              >
                {r.badge}
              </span>
            )}
          </Tag>
        )
      })}
      {children}
    </div>
  )
})

export default CodeRows
