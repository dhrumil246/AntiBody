import { parseDiff } from '../lib/replay.js'

export function Wordmark({ className = '' }) {
  return (
    <span className={`font-display font-bold tracking-[0.04em] ${className}`}>
      ANTI<span className="text-teal">BODY</span>
    </span>
  )
}

export function GateSquares({ gates, size = 'md' }) {
  const keys = ['V1', 'V2', 'V3', 'V4', 'V5']
  const dims = size === 'lg' ? 'h-11 w-11 text-[13px]' : 'h-8 w-8 text-[11px]'
  return (
    <div className="flex gap-1.5">
      {keys.map((k) => {
        const val = gates ? gates[k] : undefined
        const cls =
          val === true
            ? 'bg-good text-on-good border-good'
            : val === false
              ? 'bg-coral text-on-coral border-coral'
              : 'bg-line/60 text-mute border-line'
        return (
          <div
            key={k}
            className={`flex items-center justify-center rounded-md border font-bold transition-all duration-300 ${dims} ${cls}`}
          >
            {k}
          </div>
        )
      })}
    </div>
  )
}

export function DiffBlock({ diff, maxLines = 8, className = '', onlyChanges = false, nowrap = false }) {
  let lines = parseDiff(diff).filter(
    (l) => l.kind !== 'hdr' && (!onlyChanges || l.kind === 'add' || l.kind === 'del'),
  )
  if (onlyChanges) {
    // compact lane preview: interleave the first removed and first added lines
    const dels = lines.filter((l) => l.kind === 'del')
    const adds = lines.filter((l) => l.kind === 'add')
    const inter = []
    for (let i = 0; i < Math.max(dels.length, adds.length); i++) {
      if (dels[i]) inter.push(dels[i])
      if (adds[i]) inter.push(adds[i])
    }
    lines = inter
  }
  const shown = lines.slice(0, maxLines)
  if (!shown.length) return null
  return (
    <pre
      className={`overflow-hidden font-mono text-[13px] leading-relaxed ${
        nowrap ? 'whitespace-pre' : 'whitespace-pre-wrap break-words'
      } ${className}`}
    >
      {shown.map((l, i) => (
        <div
          key={i}
          className={
            (l.kind === 'add'
              ? 'text-good bg-good/8'
              : l.kind === 'del'
                ? 'text-coral bg-coral/8'
                : 'text-ink/80') +
            ' rounded px-1.5 ' +
            (nowrap ? 'overflow-hidden text-ellipsis' : '')
          }
        >
          {l.text}
        </div>
      ))}
      {lines.length > maxLines && (
        <div className="px-1.5 text-mute">… +{lines.length - maxLines} more lines</div>
      )}
    </pre>
  )
}

const STAGES = [
  ['injected', 'injected'],
  ['detected', 'detected'],
  ['first_candidate', 'first patch'],
  ['verified', 'verified'],
  ['swapped', 'swapped'],
]

export function stageTimes(state) {
  const t = {}
  if (state.injected) t.injected = state.injected.t
  if (state.detected) t.detected = state.detected.t
  if (state.firstCandidate != null) t.first_candidate = state.firstCandidate
  const timings = state.swapped?.timings || state.unhealed?.timings
  if (timings) {
    t.first_candidate = timings.first_candidate ?? t.first_candidate
    t.verified = timings.verified || t.verified
  }
  if (state.swapped?.t != null) t.swapped = state.swapped.t
  if (state.unhealed?.t != null) t.swapped = state.unhealed.t
  return t
}

export function fmtMs(ms) {
  if (ms == null) return '—'
  return ms < 1000 ? `${Math.round(ms)}ms` : `${(ms / 1000).toFixed(2)}s`
}

export function StageStrip({ state }) {
  const t = stageTimes(state)
  const order = ['injected', 'detected', 'first_candidate', 'verified', 'swapped']
  const currentIdx = Math.max(
    0,
    order.reduce((acc, k, i) => (t[k] != null ? i : acc), -1),
  )
  return (
    <div className="grid grid-cols-5 gap-2">
      {STAGES.map(([key, label], i) => {
        const done = t[key] != null
        const active = i === currentIdx && state.stage !== 'idle'
        return (
          <div
            key={key}
            className={`relative rounded-xl border px-3 py-2.5 transition-all duration-300 ${
              done
                ? 'border-teal/60 bg-teal/8'
                : active
                  ? 'border-coral/50 bg-coral/5'
                  : 'border-line bg-panel2/50'
            }`}
          >
            <div className="text-[10px] uppercase tracking-[0.14em] text-mute">{label}</div>
            <div
              className={`mt-0.5 font-mono text-lg font-bold ${
                done ? 'text-teal' : 'text-mute/60'
              }`}
            >
              {fmtMs(t[key])}
            </div>
            {done && <div className="absolute right-2 top-2 h-1.5 w-1.5 rounded-full bg-teal shadow-[0_0_8px_var(--color-teal)]" />}
          </div>
        )
      })}
    </div>
  )
}

export function Pill({ children, tone = 'neutral', className = '' }) {
  const tones = {
    neutral: 'border-line text-mute bg-panel2/60',
    teal: 'border-teal/50 text-teal bg-teal/10',
    coral: 'border-coral/50 text-coral bg-coral/10',
    good: 'border-good/50 text-good bg-good/10',
    warn: 'border-warn/50 text-warn bg-warn/10',
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-[0.08em] ${tones[tone]} ${className}`}
    >
      {children}
    </span>
  )
}
