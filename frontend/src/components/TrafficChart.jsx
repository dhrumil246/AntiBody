// Rolling traffic chart: teal line = requests/s, coral bars = failed requests per tick.
export default function TrafficChart({ history = [], rps = 0, errRate = 0, total = 0, failed = 0 }) {
  const W = 640
  const H = 150
  const pad = 6
  const maxRps = Math.max(50, ...history.map((h) => h.rps), 10)
  const maxFail = Math.max(8, ...history.map((h) => h.failedDelta || 0), 1)
  const n = Math.max(history.length, 2)
  const x = (i) => pad + (i / (n - 1)) * (W - pad * 2)
  const yRps = (v) => H - pad - (v / maxRps) * (H - pad * 2)
  const yFail = (v) => H - pad - (v / maxFail) * (H - pad * 2)

  const line = history.map((h, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${yRps(h.rps).toFixed(1)}`).join(' ')
  const area = history.length
    ? `${line} L${x(history.length - 1).toFixed(1)},${H - pad} L${x(0).toFixed(1)},${H - pad} Z`
    : ''
  const barW = Math.max(2, (W - pad * 2) / Math.max(n, 60) - 1)

  return (
    <div className="glass rounded-2xl p-4">
      <div className="mb-2 flex items-center justify-between">
        <div className="text-[10px] uppercase tracking-[0.16em] text-mute">live traffic</div>
        <div className="flex items-center gap-4 text-xs">
          <span className="flex items-center gap-1.5 text-teal">
            <span className="h-1.5 w-1.5 rounded-full bg-teal" />
            {rps.toFixed(1)} req/s
          </span>
          <span className={errRate > 0.5 ? 'text-coral' : 'text-mute'}>
            {errRate.toFixed(2)}% errors
          </span>
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-[150px] w-full" preserveAspectRatio="none">
        {[0.25, 0.5, 0.75].map((f) => (
          <line
            key={f}
            x1={pad}
            x2={W - pad}
            y1={H * f}
            y2={H * f}
            stroke="#1c2a3a"
            strokeDasharray="3 5"
            strokeWidth="1"
          />
        ))}
        {history.map((h, i) =>
          h.failedDelta > 0 ? (
            <rect
              key={i}
              x={x(i) - barW / 2}
              y={yFail(h.failedDelta)}
              width={barW}
              height={Math.max(2, H - pad - yFail(h.failedDelta))}
              fill="rgba(251,113,133,0.55)"
              rx="1"
            />
          ) : null,
        )}
        {history.length > 1 && (
          <>
            <path d={area} fill="rgba(94,234,212,0.10)" />
            <path d={line} fill="none" stroke="#5eead4" strokeWidth="2" strokeLinejoin="round" />
            <circle
              cx={x(history.length - 1)}
              cy={yRps(history[history.length - 1].rps)}
              r="3.5"
              fill="#5eead4"
            />
          </>
        )}
      </svg>
      <div className="mt-1 flex justify-between text-[10px] uppercase tracking-[0.12em] text-mute">
        <span>{total.toLocaleString()} requests</span>
        <span className={failed > 0 ? 'text-coral' : ''}>{failed} failed</span>
      </div>
    </div>
  )
}
