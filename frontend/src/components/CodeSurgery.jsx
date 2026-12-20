import { capital, count, useSite } from '../lib/site.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import CodeRows, { ROW_H } from './CodeRows.jsx'
import { editSpan, lineOf, shortPath, splitLines } from '../lib/code.js'

const OP_WORDS = {
  flip_compare: 'flipped comparison',
  swap_arith: 'swapped operator',
  off_by_one: 'off by one',
  delete_stmt: 'deleted statement',
  drop_none_check: 'inverted None check',
  return_none: 'returns None',
  status_code: 'wrong status',
  sql_clause: 'dropped WHERE',
  custom: 'hand-written bug',
}

function laneStatus(lane, winner, stage) {
  if (!lane) return 'thinking'
  if (lane.agent === winner) return 'winner'
  if (lane.gated) return lane.passed ? 'passed' : 'rejected'
  if (lane.arrived) return lane.error ? 'rejected' : 'docked'
  if (stage === 'swapped' || stage === 'unhealed') return 'rejected'
  return 'thinking'
}

const CURSOR_TONE = {
  thinking: { fill: 'var(--color-teal)', chip: 'bg-teal/90 text-ground', opacity: 0.8 },
  docked: { fill: 'var(--color-warn)', chip: 'bg-warn text-ground', opacity: 1 },
  passed: { fill: 'var(--color-good)', chip: 'bg-good text-ground', opacity: 1 },
  winner: { fill: 'var(--color-good)', chip: 'bg-good text-ground', opacity: 1 },
  rejected: { fill: 'var(--color-coral)', chip: 'bg-coral/80 text-ground', opacity: 0.35 },
}

function Cursor({ name, status, top, left, note }) {
  const tone = CURSOR_TONE[status]
  return (
    <div
      className="pointer-events-none absolute z-10 flex items-start gap-1"
      style={{
        transform: `translate3d(${left}px, ${top}px, 0)`,
        transition: 'transform 0.75s cubic-bezier(0.22, 1, 0.36, 1), opacity 0.4s',
        opacity: tone.opacity,
        left: 0,
        top: 0,
      }}
    >
      <svg width="13" height="17" viewBox="0 0 13 17" className="mt-0.5 drop-shadow-[0_2px_4px_var(--shade)]">
        <path d="M1 1v13.5l3.6-3.4 2.4 5.4 2.2-1-2.4-5.3H12L1 1Z" fill={tone.fill} stroke="var(--color-ground)" strokeWidth="1.2" strokeLinejoin="round" />
      </svg>
      <span className={`mt-2.5 whitespace-nowrap rounded-md px-1.5 py-px font-sans text-[10.5px] font-bold shadow-[0_2px_8px_var(--shade)] ${tone.chip}`}>
        {name.replace('agent-', 'a')}
        {note ? <span className="font-medium opacity-80"> {note}</span> : null}
      </span>
    </div>
  )
}

export default function CodeSurgery({ state, height = 420 }) {
  const { config } = useSite()
  const { stage, mutant, sources = {}, lanes = {}, winner } = state
  const files = useMemo(() => {
    // The file with the bug first, then by name.
    const rank = (f) => (f === mutant?.path ? 0 : 1)
    return Object.keys(sources).sort((a, b) => rank(a) - rank(b) || a.localeCompare(b))
  }, [sources, mutant?.path])
  const [file, setFile] = useState(mutant?.path || files[0])
  const userPicked = useRef(false)
  const scroller = useRef(null)
  const [width, setWidth] = useState(640)

  useEffect(() => {
    userPicked.current = false
    setFile(mutant?.path || files[0])
  }, [mutant?.path, mutant?.after, files])

  useEffect(() => {
    const el = scroller.current
    if (!el || !('ResizeObserver' in window)) return
    const ro = new ResizeObserver(([e]) => setWidth(e.contentRect.width))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const src = sources[file] || ''
  const lines = useMemo(() => splitLines(src), [src])

  const winnerLane = winner ? lanes[winner] : null
  const healed = stage === 'swapped' || (stage === 'verified' && winnerLane)
  const winnerEdits = useMemo(
    () => (healed && winnerLane?.editList ? winnerLane.editList.filter((e) => e.path === file) : []),
    [healed, winnerLane, file],
  )

  // rows + map from source line -> row index
  const { rows, rowOf, bugRow, fixRow } = useMemo(() => {
    const rows = []
    const rowOf = {}
    const bug = mutant && mutant.path === file ? editSpan(src, mutant.before, mutant.after) : null
    const fixes = []
    for (const e of winnerEdits) {
      const span = editSpan(src.replace(e.old, e.new), e.old, e.new)
      const at = lineOf(src, e.old)
      if (span && at != null) {
        const oldLines = e.old.replace(/\r\n/g, '\n').split('\n')
        const newLines = e.new.replace(/\r\n/g, '\n').split('\n')
        let p = 0
        while (p < oldLines.length && p < newLines.length && oldLines[p] === newLines[p]) p++
        fixes.push({ from: at + p, count: span.removed.length, added: span.added })
      }
    }
    let bugRow = null
    let fixRow = null
    const opWord = OP_WORDS[mutant?.operator] || mutant?.operator
    for (let i = 1; i <= lines.length; i++) {
      if (bug && bug.removed.length && i === bug.start && bug.added.length === 0 && !fixes.length) {
        bug.removed.forEach((text, j) =>
          rows.push({ key: `ghost-${j}`, sign: '−', text, kind: 'ghost', badge: j === 0 ? `deleted · ${opWord}` : null }),
        )
        bugRow = rows.length - bug.removed.length
      }
      const fix = fixes.find((f) => f.from === i)
      if (fix) {
        if (fixRow == null) fixRow = rows.length
        for (let j = 0; j < fix.count; j++) {
          const ln = i + j
          rows.push({ key: `del-${ln}`, sign: '−', text: lines[ln - 1] ?? '', kind: 'del' })
          rowOf[ln] = rows.length - 1
        }
        fix.added.forEach((text, j) =>
          rows.push({
            key: `add-${i}-${j}`,
            sign: '+',
            text,
            kind: 'add',
            badge: j === 0 ? `${winner} · verified` : null,
            badgeTone: 'good',
          }),
        )
        if (fix.count === 0) {
          // pure insertion: the original line still follows
        } else {
          i += fix.count - 1
          continue
        }
      }
      const inBug = bug && !fixes.length && i >= bug.start && i <= bug.end
      if (inBug && bugRow == null) bugRow = rows.length
      rows.push({
        key: `l-${i}`,
        no: i,
        text: lines[i - 1],
        kind: inBug ? 'bug' : 'plain',
        badge: inBug && i === bug.start ? (mutant.planted ? `your bug · ${opWord}` : `bug · ${opWord}`) : null,
      })
      rowOf[i] = rows.length - 1
    }
    return { rows, rowOf, bugRow, fixRow }
  }, [lines, src, mutant, file, winnerEdits, winner])

  // where each agent points
  const [scan, setScan] = useState({})
  const searching = stage === 'detected' || stage === 'swarm' || stage === 'verified'
  useEffect(() => {
    if (!searching || !lines.length) return
    const tick = () =>
      setScan(() => {
        const next = {}
        for (let i = 1; i <= 8; i++) {
          // wander, biased toward the area around the bug: agents read the failing path
          const center = bugRow ?? Math.floor(rows.length / 2)
          const spread = Math.max(8, Math.floor(rows.length * 0.45))
          next[`agent-${i}`] = Math.max(0, Math.min(rows.length - 1, center + Math.round((Math.random() * 2 - 1) * spread)))
        }
        return next
      })
    tick()
    const id = setInterval(tick, 900)
    return () => clearInterval(id)
  }, [searching, lines.length, bugRow, rows.length])

  const laneNames = Object.keys(lanes).sort((a, b) => Number(a.split('-')[1]) - Number(b.split('-')[1]))
  const cursors = []
  const elsewhere = {}
  const showCursors = stage !== 'idle' && stage !== 'injected' && stage !== 'error'
  if (showCursors) {
    laneNames.forEach((name, idx) => {
      const lane = lanes[name]
      const status = laneStatus(lane, winner, stage)
      let row = scan[name] ?? bugRow ?? 0
      let note = ''
      const edit = lane?.editList?.[0]
      if (lane?.arrived && edit) {
        if (edit.path !== file) {
          elsewhere[edit.path] = (elsewhere[edit.path] || 0) + 1
          note = `→ ${shortPath(edit.path)}`
          row = 0
        } else {
          const ln = lineOf(src, edit.old)
          const r = ln != null ? rowOf[ln] : null
          row = status === 'winner' && fixRow != null ? fixRow : r ?? row
        }
      } else if (lane?.arrived && lane.error) {
        note = 'no patch'
      }
      if (stage === 'swapped' && status !== 'winner') return
      const lane0 = idx % 4
      const left = Math.min(width - 150, Math.max(120, width * 0.52 + lane0 * 46 + (idx >= 4 ? 22 : 0)))
      cursors.push(<Cursor key={name} name={name} status={status} top={row * ROW_H + 2} left={left} note={note} />)
    })
  }

  // keep the interesting line in view
  const focusRow = healed ? fixRow ?? bugRow : bugRow
  useEffect(() => {
    const el = scroller.current
    if (!el || userPicked.current || focusRow == null) return
    const top = Math.max(0, focusRow * ROW_H - el.clientHeight * 0.38)
    el.scrollTo({ top, behavior: 'smooth' })
  }, [focusRow, file])

  if (!files.length) {
    return (
      <div className="flex items-center justify-center rounded-xl border border-dashed border-line text-sm text-mute" style={{ height }}>
        Source arrives with the next incident.
      </div>
    )
  }

  const status =
    stage === 'injected'
      ? 'Bug is live. Traffic is about to hit it.'
      : stage === 'detected'
        ? `Detector fired. ${capital(count(config?.agents, 'agent'))} are reading the failing requests.`
        : stage === 'swarm'
          ? `${Object.values(lanes).filter((l) => l.arrived).length} of ${laneNames.length} agents have proposed a patch`
          : stage === 'verified'
            ? `${winner}'s patch passed every gate`
            : stage === 'swapped'
              ? `${winner}'s patch is live. The feature stayed.`
              : stage === 'unhealed'
                ? 'No patch passed every gate. Rolled back.'
                : ''

  return (
    <div className="overflow-hidden rounded-xl border border-line bg-code">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-panel2/70 px-2 py-1.5">
        <div className="flex items-center gap-1" role="tablist" aria-label="Source files">
          {files.map((f) => {
            const isBug = mutant?.path === f
            return (
              <button
                key={f}
                role="tab"
                aria-selected={f === file}
                onClick={() => {
                  userPicked.current = true
                  setFile(f)
                }}
                className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 font-mono text-xs transition ${
                  f === file ? 'bg-ground text-ink' : 'text-mute hover:text-ink'
                }`}
              >
                {isBug && <span className={`h-1.5 w-1.5 rounded-full ${healed ? 'bg-good' : 'bg-coral'}`} />}
                {shortPath(f)}
                {elsewhere[f] ? <span className="rounded bg-warn/20 px-1 text-[10px] font-bold text-warn">{elsewhere[f]}</span> : null}
              </button>
            )
          })}
        </div>
        <span className={`pr-1 text-[11.5px] ${stage === 'swapped' ? 'text-good' : stage === 'unhealed' ? 'text-coral' : 'text-mute'}`}>{status}</span>
      </div>
      <div ref={scroller} data-lenis-prevent className="relative overflow-auto py-2" style={{ height }}>
        <CodeRows rows={rows}>{cursors}</CodeRows>
      </div>
    </div>
  )
}
