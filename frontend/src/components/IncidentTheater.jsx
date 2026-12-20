import { motion, AnimatePresence } from 'motion/react'
import { DiffBlock, GateSquares, Pill, StageStrip, fmtMs } from './ui.jsx'
import { editsToDiff } from '../lib/replay.js'

function uniqueSamples(samples = []) {
  const seen = new Set()
  const out = []
  for (const s of samples) {
    const key = `${s.method} ${s.path} ${s.invariant}`
    if (seen.has(key)) continue
    seen.add(key)
    out.push(s)
  }
  return out.slice(0, 4)
}

function LaneCard({ lane, winner, decided }) {
  const { agent, arrived, tokens, tok_s, edits, error, diff, gates, gated, passed, reasons } = lane
  const isWinner = winner === agent
  const lost = decided && !isWinner
  let border = 'border-line'
  let glow = ''
  if (arrived && !gated) border = 'border-warn/60'
  if (gated && passed) {
    border = 'border-good'
    glow = 'shadow-good'
  }
  if (gated && !passed) border = 'border-coral/60'
  if (isWinner) {
    border = 'border-good'
    glow = 'shadow-good'
  }
  const reasonText = reasons
    ? Object.entries(reasons)
        .map(([k, v]) => `${k}: ${String(v).split('\n')[0].slice(0, 120)}`)
        .join('\n')
    : undefined

  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 14, scale: 0.97 }}
      animate={{ opacity: lost ? 0.45 : 1, y: 0, scale: 1 }}
      transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
      title={reasonText}
      className={`relative flex flex-col rounded-xl border bg-panel2/80 p-3 transition-all duration-300 ${border} ${glow}`}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-bold text-mute">{agent}</span>
        {isWinner ? (
          <Pill tone="good">winner</Pill>
        ) : gated ? (
          <Pill tone={passed ? 'good' : 'coral'}>{passed ? 'passed' : 'failed'}</Pill>
        ) : arrived ? (
          <Pill tone="warn">candidate</Pill>
        ) : (
          <span className="text-[10px] uppercase tracking-widest text-mute/70">thinking</span>
        )}
      </div>

      {!arrived && (
        <div className="mt-3 flex items-center gap-1.5 text-xs text-mute">
          <span className="blink h-1.5 w-1.5 rounded-full bg-mute" />
          reading failing requests…
        </div>
      )}

      {arrived && (
        <>
          <div className="mt-1.5 font-mono text-[13px] font-bold text-ink">
            {error ? (
              <span className="text-coral">{String(error).slice(0, 48)}</span>
            ) : (
              <>
                {edits} edit{edits === 1 ? '' : 's'} · {tokens} tok
                {tok_s ? <span className="text-mute"> · {tok_s} tok/s</span> : null}
              </>
            )}
          </div>
          {diff ? (
            <div className="mt-2 max-h-[84px] overflow-hidden rounded-lg bg-ground/70 p-1.5">
              <DiffBlock
                diff={diff}
                maxLines={3}
                onlyChanges
                nowrap
                className="text-[11px] leading-snug"
              />
            </div>
          ) : null}
          <div className="mt-auto pt-2.5">
            {gated ? (
              <GateSquares gates={gates} />
            ) : (
              <div className="text-[10px] uppercase tracking-[0.14em] text-mute/70">
                waiting for a verifier slot…
              </div>
            )}
          </div>
        </>
      )}
    </motion.div>
  )
}

function HotSwapFlow({ state }) {
  const { stage, injected, swapped, unhealed, winner } = state
  if (!injected) return null
  const healed = stage === 'swapped'
  const rolled = stage === 'unhealed'
  const brokenStopped = healed || rolled
  const node = 'flex flex-col items-center justify-center rounded-xl border px-4 py-2.5 text-center'
  return (
    <div className="glass rounded-2xl p-4">
      <div className="mb-3 flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-[0.16em] text-mute">
          traffic routing · hot swap
        </span>
        <span className="text-[11px] text-mute">
          {healed ? (
            <span className="text-good">patched app is live — broken process stopped</span>
          ) : rolled ? (
            <span className="text-coral">rolled back to previous live version</span>
          ) : (
            <span className="text-coral">traffic hitting the broken deploy</span>
          )}
        </span>
      </div>
      <div className="flex items-center gap-3">
        <div className={`${node} border-line bg-panel2`}>
          <span className="text-[10px] uppercase tracking-widest text-mute">proxy</span>
          <span className="font-mono text-sm font-bold">:8100</span>
        </div>

        <div className="relative h-10 flex-1">
          <svg className="h-full w-full" preserveAspectRatio="none" viewBox="0 0 200 40">
            <line
              x1="0"
              y1="20"
              x2="200"
              y2="20"
              stroke={healed ? '#4ade80' : '#fb7185'}
              strokeWidth="2"
              className="flow-line"
              opacity="0.85"
            />
            <polygon points="196,14 200,20 196,26" fill={healed ? '#4ade80' : '#fb7185'} />
          </svg>
          <span className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 rounded bg-ground px-1.5 text-[10px] uppercase tracking-widest text-mute">
            {healed ? 'live traffic' : rolled ? 'rollback' : 'broken traffic'}
          </span>
        </div>

        <div
          className={`${node} ${
            brokenStopped ? 'border-line bg-panel2/40 opacity-50 line-through' : 'border-coral bg-coral/10'
          }`}
        >
          <span className="text-[10px] uppercase tracking-widest text-mute">broken deploy</span>
          <span className="font-mono text-sm font-bold">:8102</span>
        </div>

        <div
          className={`${node} transition-all duration-500 ${
            healed ? 'border-good bg-good/10 shadow-good' : 'border-line bg-panel2/40 opacity-45'
          }`}
        >
          <span className="text-[10px] uppercase tracking-widest text-mute">
            {healed ? `healed · ${winner}` : 'verified patch'}
          </span>
          <span className="font-mono text-sm font-bold">{healed ? ':8110' : 'V1–V5'}</span>
        </div>
      </div>
    </div>
  )
}

export default function IncidentTheater({ state, meta = {} }) {
  const { stage, injected, detected, samples, lanes, order, winner, swapped, unhealed } = state
  const decided = stage === 'swapped' || stage === 'unhealed' || stage === 'verified'
  const laneNames = Object.keys(lanes).sort((a, b) => {
    const na = Number(a.split('-')[1])
    const nb = Number(b.split('-')[1])
    return na - nb
  })
  const featureTitle = state.featureTitle || meta.feature_title || ''
  const winnerDiff =
    swapped?.winner_diff ||
    meta.winner_diff ||
    editsToDiff(swapped?.winner_edits || meta.winner?.edits || [])
  const detectToSwap =
    swapped && detected ? Math.max(0, swapped.t - detected.t) : swapped?.timings?.detected
  const briefSamples = uniqueSamples(samples)

  return (
    <div className="flex flex-col gap-4">
      <StageStrip state={state} />

      <div className="glass rounded-2xl p-4 sm:p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="text-[10px] uppercase tracking-[0.18em] text-mute">
              incident theater
            </span>
            {state.stage === 'error' && <Pill tone="coral">error</Pill>}
            {stage === 'injected' && <Pill tone="coral">infected</Pill>}
            {stage === 'detected' && <Pill tone="warn">detected</Pill>}
            {stage === 'swarm' && <Pill tone="warn">swarm racing</Pill>}
            {stage === 'verified' && <Pill tone="teal">verified</Pill>}
            {stage === 'swapped' && <Pill tone="good">healed</Pill>}
            {stage === 'unhealed' && <Pill tone="coral">rolled back</Pill>}
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {featureTitle && <Pill tone="teal">{featureTitle}</Pill>}
            {meta.operator && <Pill>{meta.operator}</Pill>}
            {meta.file && <Pill>{meta.file}</Pill>}
          </div>
        </div>

        {stage === 'idle' &&
          (meta.isReplay ? (
            <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-line px-6 py-14 text-center">
              <span className="pulse-coral h-2.5 w-2.5 rounded-full bg-coral" />
              <div className="font-display text-xl font-bold">
                Injecting a real bug into {featureTitle || meta.feature_title || 'a live deploy'}…
              </div>
              <p className="max-w-md text-sm leading-relaxed text-mute">
                Live traffic is about to hit the broken deploy. Watch the detector fire.
              </p>
            </div>
          ) : (
            <div className="flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-line px-6 py-14 text-center">
              <div className="font-display text-xl font-bold">The app is healthy. Break it.</div>
              <p className="max-w-md text-sm leading-relaxed text-mute">
                Press <span className="text-coral">Break My App</span> to inject a real mutant bug
                into a live feature deploy. Antibody detects it from live traffic, races eight
                agents, and proves the fix through five gates before hot-swapping.
              </p>
            </div>
          ))}

        {stage === 'error' && (
          <div className="rounded-xl border border-coral/50 bg-coral/10 p-4 text-sm">
            <div className="font-bold text-coral">Break failed: {state.error}</div>
            <div className="mt-1 text-mute">
              If the model key is missing, use{' '}
              <span className="text-ink">Replays</span> — all saved incidents replay offline
              with no API key.
            </div>
          </div>
        )}

        <AnimatePresence>
          {injected && stage !== 'error' && (
            <motion.div
              key="infected"
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              className="overflow-hidden"
            >
              <div
                className={`mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-3 ${
                  stage === 'injected'
                    ? 'hatch border-coral/60 bg-coral/10'
                    : 'border-line bg-panel2/60'
                }`}
              >
                <div className="flex items-center gap-2.5">
                  <span
                    className={`h-2 w-2 rounded-full ${
                      stage === 'injected' ? 'bg-coral pulse-coral' : 'bg-coral/60'
                    }`}
                  />
                  <span className="text-sm">
                    <span className="text-mute">deploy live:</span>{' '}
                    <span className="font-bold">{featureTitle || injected.feature}</span>
                    <span className="text-mute">
                      {' '}
                      — a real bug was injected into live traffic
                    </span>
                  </span>
                </div>
                <span className="font-mono text-xs text-mute">
                  injected in {fmtMs(injected.t)}
                </span>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {detected && briefSamples.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            className="mb-4 rounded-xl border border-warn/40 bg-warn/5 p-4"
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-[0.16em] text-warn">
                what users saw
              </span>
              <span className="font-mono text-xs text-mute">
                detected at {fmtMs(detected.t)} · {samples.length} failing samples
              </span>
            </div>
            <div className="grid gap-1.5">
              {briefSamples.map((s, i) => (
                <div
                  key={i}
                  className="flex flex-wrap items-center gap-2 rounded-lg bg-ground/60 px-3 py-2 font-mono text-xs"
                >
                  <span className="font-bold text-coral">{s.method}</span>
                  <span className="text-ink">{s.path}</span>
                  <span className="text-mute">·</span>
                  <span className="text-warn">{s.invariant}</span>
                  <span className="text-mute">failed</span>
                  <span className="text-mute">— {s.detail}</span>
                  {stage === 'swapped' && (
                    <span className="ml-auto rounded-full bg-good/15 px-2 py-0.5 text-[10px] font-bold text-good">
                      now passes
                    </span>
                  )}
                </div>
              ))}
            </div>
          </motion.div>
        )}

        {laneNames.length > 0 && (
          <div className="mb-4">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-[0.16em] text-mute">
                swarm lanes · {order.length}/{laneNames.length} replied
              </span>
              <span className="text-[11px] text-mute">
                agents see failing requests + source only — never the diff, never the tests
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
              {laneNames.map((name) => (
                <LaneCard
                  key={name}
                  lane={lanes[name]}
                  winner={winner}
                  decided={decided}
                />
              ))}
            </div>
          </div>
        )}

        <HotSwapFlow state={state} />

        {stage === 'swapped' && (
          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className="mt-4 rounded-xl border border-good/50 bg-good/8 p-4 shadow-good"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="font-display text-lg font-bold text-good">
                Rollback would have removed: {featureTitle || state.feature} — kept
              </div>
              <div className="flex flex-wrap gap-2">
                {detectToSwap != null && (
                  <Pill tone="teal">detect→swap {fmtMs(detectToSwap)}</Pill>
                )}
                <Pill tone="good">winner {winner}</Pill>
                {meta.models?.length ? <Pill>{meta.models.join(' · ')}</Pill> : null}
              </div>
            </div>
            {winnerDiff && (
              <div className="mt-3 rounded-lg bg-ground/80 p-3">
                <div className="mb-1.5 flex items-center justify-between text-[10px] uppercase tracking-[0.14em] text-mute">
                  <span>winning patch</span>
                  <span>{swapped?.feature_title || featureTitle}</span>
                </div>
                <DiffBlock diff={winnerDiff} maxLines={10} className="text-[13px]" />
              </div>
            )}
          </motion.div>
        )}

        {stage === 'unhealed' && (
          <motion.div
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            className="mt-4 rounded-xl border border-coral/50 bg-coral/10 p-4"
          >
            <div className="font-display text-lg font-bold text-coral">
              unhealed — rolled back ({featureTitle || state.feature} removed)
            </div>
            <div className="mt-1 text-sm text-mute">
              No candidate passed all five gates, so the proxy returned to the previous live
              version. The incident and every failed gate reason are saved in evidence.
            </div>
          </motion.div>
        )}
      </div>
    </div>
  )
}
