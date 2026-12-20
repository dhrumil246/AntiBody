import { Suspense, lazy, useState } from 'react'
import { motion, AnimatePresence } from 'motion/react'
import { DiffBlock, GateSquares, Pill, StageStrip, fmtMs } from './ui.jsx'
import { editsToDiff } from '../lib/replay.js'
import CodeSurgery from './CodeSurgery.jsx'
import PostmortemPanel from './Postmortem.jsx'

const ImmuneScene = lazy(() => import('./three/ImmuneScene.jsx'))

export function Immune(props) {
  return (
    <Suspense fallback={<div className={props.className} />}>
      <ImmuneScene {...props} />
    </Suspense>
  )
}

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

function featureName(slug) {
  const map = { gift_cards: 'Gift cards', wishlist: 'Wishlist', reviews: 'Product reviews' }
  return map[slug] || slug || ''
}

function LaneCard({ lane, winner, decided }) {
  const { agent, arrived, tokens, tok_s, edits, error, diff, gates, gated, passed, reasons, details } = lane
  const isWinner = winner === agent
  // Saved runs from before the verifier-port fix: the patch was never run, so it did not fail.
  const untested = gated && !passed && reasons?.V1 === 'port_in_use'
  const lost = decided && !isWinner
  let border = 'border-line'
  let glow = ''
  if (arrived && !gated) border = 'border-warn/60'
  if (gated && passed) {
    border = 'border-good'
    glow = 'shadow-good'
  }
  if (gated && !passed && !untested) border = 'border-coral/60'
  if (isWinner) {
    border = 'border-good'
    glow = 'shadow-good'
  }
  const failedGate = gated && !passed && !untested ? ['V1', 'V2', 'V3', 'V4', 'V5'].find((g) => !gates?.[g]) : null
  const why = failedGate ? String(reasons?.[failedGate] || '').split('\n')[0].slice(0, 90) : ''
  const tip = [
    ...Object.entries(details || {}).map(([k, v]) => `${k}: ${v}`),
    ...Object.entries(reasons || {}).map(([k, v]) => `${k}: ${String(v).split('\n')[0].slice(0, 140)}`),
  ].join('\n')

  return (
    <motion.div
      layout
      title={tip || undefined}
      initial={{ opacity: 0, y: 14, scale: 0.97 }}
      animate={{ opacity: lost ? 0.5 : 1, y: 0, scale: 1 }}
      transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
      className={`relative flex flex-col rounded-xl border bg-panel2/80 p-3 transition-all duration-300 ${border} ${glow}`}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs font-bold text-mute">{agent}</span>
        {isWinner ? (
          <Pill tone="good">winner</Pill>
        ) : untested ? (
          <span className="text-[11px] text-mute/80">not verified</span>
        ) : gated ? (
          <Pill tone={passed ? 'good' : 'coral'}>{passed ? 'passed' : `failed ${failedGate}`}</Pill>
        ) : arrived ? (
          <Pill tone={error ? 'coral' : 'warn'}>{error ? 'no patch' : 'candidate'}</Pill>
        ) : (
          <span className="text-[11px] text-mute/80">{decided ? 'stopped' : 'thinking'}</span>
        )}
      </div>

      {!arrived && !decided && (
        <div className="mt-3 flex items-center gap-1.5 text-xs text-mute">
          <span className="blink h-1.5 w-1.5 rounded-full bg-mute" />
          reading failing requests…
        </div>
      )}
      {!arrived && decided && <div className="mt-3 text-xs text-mute/80">{winner ? `not needed: ${winner} won` : 'no answer in time'}</div>}

      {arrived && (
        <>
          <div className="mt-1.5 font-mono text-[12.5px] font-bold text-ink">
            {error ? (
              <span className="text-coral">{String(error).slice(0, 48)}</span>
            ) : (
              <>
                {edits} edit{edits === 1 ? '' : 's'} · {tokens} tok
                {tok_s ? <span className="font-normal text-mute"> · {tok_s} tok/s</span> : null}
              </>
            )}
          </div>
          {diff ? (
            <div className="mt-2 max-h-[84px] overflow-hidden rounded-lg bg-ground/70 p-1.5">
              <DiffBlock diff={diff} maxLines={3} onlyChanges nowrap className="text-[11px] leading-snug" />
            </div>
          ) : null}
          {why && <div className="mt-1.5 line-clamp-2 text-[11px] leading-snug text-coral/90">{why}</div>}
          <div className="mt-auto pt-2.5">
            {untested ? (
              <div className="text-[11px] text-mute/80">never run: every verifier port was busy</div>
            ) : gated ? (
              <GateSquares gates={gates} />
            ) : error ? null : (
              <div className="text-[11px] text-mute/80">{decided ? (winner ? `not verified: ${winner} won first` : 'not verified') : 'waiting for a verifier slot…'}</div>
            )}
          </div>
        </>
      )}
    </motion.div>
  )
}

function HotSwapFlow({ state }) {
  const { stage, injected, winner } = state
  if (!injected) return null
  const healed = stage === 'swapped'
  const rolled = stage === 'unhealed'
  const brokenStopped = healed || rolled
  const node = 'flex flex-col items-center justify-center rounded-xl border px-4 py-2.5 text-center'
  return (
    <div className="rounded-2xl border border-line bg-panel2/40 p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-bold text-ink">Traffic routing</span>
        <span className="text-[12px]">
          {healed ? (
            <span className="text-good">patched app is live — broken process stopped</span>
          ) : rolled ? (
            <span className="text-coral">rolled back to the previous live version</span>
          ) : (
            <span className="text-coral">traffic is hitting the broken deploy</span>
          )}
        </span>
      </div>
      <div className="flex items-center gap-3">
        <div className={`${node} border-line bg-panel2`}>
          <span className="text-[11px] text-mute">proxy</span>
          <span className="font-mono text-sm font-bold">:8100</span>
        </div>
        <div className="relative h-10 min-w-12 flex-1">
          <svg className="h-full w-full" preserveAspectRatio="none" viewBox="0 0 200 40">
            <line x1="0" y1="20" x2="200" y2="20" stroke={healed ? 'var(--color-good)' : 'var(--color-coral)'} strokeWidth="2" className="flow-line" opacity="0.85" />
            <polygon points="196,14 200,20 196,26" fill={healed ? 'var(--color-good)' : 'var(--color-coral)'} />
          </svg>
        </div>
        <div className={`${node} ${brokenStopped ? 'border-line bg-panel2/40 opacity-50 line-through' : 'border-coral bg-coral/10'}`}>
          <span className="text-[11px] text-mute">broken deploy</span>
          <span className="font-mono text-sm font-bold">:8102</span>
        </div>
        <div className={`${node} transition-all duration-500 ${healed ? 'border-good bg-good/10 shadow-good' : 'border-line bg-panel2/40 opacity-45'}`}>
          <span className="text-[11px] text-mute">{healed ? `healed · ${winner}` : 'verified patch'}</span>
          <span className="font-mono text-sm font-bold">{healed ? ':8110' : 'V1–V5'}</span>
        </div>
      </div>
    </div>
  )
}

function Outcome({ state, meta, onPostmortem }) {
  const { stage, swapped, detected, winner } = state
  const featureTitle = state.featureTitle || meta.feature_title || state.feature
  const pr = state.pr || meta.pr
  const healed = stage === 'swapped'
  const winnerDiff =
    swapped?.winner_diff || meta.winner_diff || editsToDiff(swapped?.winner_edits || meta.winner?.edits || [])
  const detectToSwap = swapped && detected ? Math.max(0, swapped.t - detected.t) : null
  const proof = (winner && state.lanes?.[winner]?.details) || {}

  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35 }}
      className={`rounded-2xl border p-5 ${healed ? 'border-good/50 bg-good/8 shadow-good' : 'border-coral/50 bg-coral/10'}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className={`font-display text-2xl font-bold tracking-tight ${healed ? 'text-good' : 'text-coral'}`}>
            {healed ? `Healed in ${fmtMs(detectToSwap)}. ${featureTitle} stays live.` : `Rolled back. ${featureTitle} was removed.`}
          </div>
          <div className="mt-1 text-sm text-mute">
            {healed
              ? `A rollback would have removed ${featureTitle}. ${winner}'s patch passed all five gates, including tests no agent saw.`
              : 'No candidate passed all five gates, so the proxy returned to the previous live version. Every gate reason is saved in evidence.'}
          </div>
        </div>
        {meta.models?.length ? <Pill>{meta.models.join(' · ')}</Pill> : null}
      </div>

      {healed && Object.keys(proof).length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {['V1', 'V2', 'V3', 'V4', 'V5'].map((g) =>
            proof[g] ? (
              <span
                key={g}
                className="inline-flex items-center gap-1.5 rounded-lg border border-good/30 bg-ground/60 px-2.5 py-1 text-[11px]"
              >
                <span className="font-bold text-good">{g}</span>
                <span className="text-mute">{proof[g]}</span>
              </span>
            ) : null,
          )}
        </div>
      )}

      {healed && winnerDiff && (
        <div className="mt-4 rounded-xl bg-ground/80 p-3">
          <DiffBlock diff={winnerDiff} maxLines={10} className="text-[13px]" />
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-3">
        {pr?.status === 'opened' && pr.url ? (
          <a
            href={pr.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-xl bg-good px-4 py-2.5 text-sm font-bold text-on-good transition hover:brightness-110"
          >
            <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
              <path d="M5 3.25a.75.75 0 1 1-1.5 0 .75.75 0 0 1 1.5 0Zm0 2.122a2.25 2.25 0 1 0-1.5 0v5.256a2.25 2.25 0 1 0 1.5 0V5.372Zm7-.122a.75.75 0 1 1 0-1.5.75.75 0 0 1 0 1.5ZM12 3a2.25 2.25 0 0 0-.75 4.372V9.5a.75.75 0 0 1-.75.75H8.06l.72-.72a.75.75 0 0 0-1.06-1.06l-2 2a.75.75 0 0 0 0 1.06l2 2a.75.75 0 1 0 1.06-1.06l-.72-.72h2.44A2.25 2.25 0 0 0 12.75 9.5V7.372A2.25 2.25 0 0 0 12 3ZM4.25 12a.75.75 0 1 1 0 1.5.75.75 0 0 1 0-1.5Z" />
            </svg>
            {pr.kind === 'issue' ? 'Issue opened' : 'Fix PR opened'} on {pr.repo}
          </a>
        ) : pr?.status === 'opening' ? (
          <span className="inline-flex items-center gap-2 rounded-xl border border-teal/40 px-4 py-2.5 text-sm text-teal">
            <span className="blink h-1.5 w-1.5 rounded-full bg-teal" />
            Opening a {pr.kind === 'issue' ? 'GitHub issue' : 'pull request'} with the postmortem…
          </span>
        ) : pr?.status === 'failed' ? (
          <span className="text-xs text-coral">PR not opened: {String(pr.error || '').slice(0, 140)}</span>
        ) : null}
        {meta.incidentId && (
          <button
            onClick={onPostmortem}
            className="rounded-xl border border-line px-4 py-2.5 text-sm font-bold text-ink transition hover:border-teal/50 hover:text-teal"
          >
            Read the postmortem
          </button>
        )}
      </div>
    </motion.div>
  )
}

/**
 * aside: optional right column (live traffic pulse, customer phone).
 * wide: lay code and 3D side by side (full-width pages); otherwise stack.
 */
export default function IncidentTheater({ state, meta = {}, aside = null, idle = null, wide = true }) {
  const { stage, injected, detected, samples, lanes, order, winner } = state
  const decided = stage === 'swapped' || stage === 'unhealed' || stage === 'verified'
  const [pmOpen, setPmOpen] = useState(false)
  const laneNames = Object.keys(lanes).sort((a, b) => Number(a.split('-')[1]) - Number(b.split('-')[1]))
  const featureTitle = state.featureTitle || meta.feature_title || ''
  const briefSamples = uniqueSamples(samples)
  const incidentId = meta.incidentId || state.swapped?.incident || state.unhealed?.incident || null
  const mutant = state.mutant || meta.mutant
  const theaterState = { ...state, mutant, sources: Object.keys(state.sources || {}).length ? state.sources : meta.sources || {} }
  const hasCode = Object.keys(theaterState.sources).length > 0
  const active = stage !== 'idle' && stage !== 'error'

  const left = (
    <div className="flex min-w-0 flex-col gap-4">
      {detected && briefSamples.length > 0 && (
        <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="rounded-2xl border border-warn/40 bg-warn/5 p-4">
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-sm font-bold text-warn">What users saw</span>
            <span className="font-mono text-xs text-mute">
              detected at {fmtMs(detected.t)} · {samples.length} failing checks
            </span>
          </div>
          <div className="grid gap-1.5">
            {briefSamples.map((s, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2 rounded-lg bg-ground/60 px-3 py-2 font-mono text-xs">
                <span className="font-bold text-coral">{s.method}</span>
                <span className="text-ink">{s.path}</span>
                <span className="text-warn">{s.invariant}</span>
                <span className="text-mute">— {s.detail}</span>
                {stage === 'swapped' && (
                  <span className="ml-auto rounded-full bg-good/15 px-2 py-0.5 text-[10px] font-bold text-good">now passes</span>
                )}
              </div>
            ))}
          </div>
        </motion.div>
      )}

      {laneNames.length > 0 && (
        <div>
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
            <span className="text-sm font-bold text-ink">
              The swarm <span className="font-normal text-mute">· {order.length}/{laneNames.length} replied</span>
            </span>
            <span className="text-[12px] text-mute">agents see failing requests and source only, never the bug or the tests</span>
          </div>
          <div className="grid grid-cols-2 gap-2.5 xl:grid-cols-4">
            {laneNames.map((name) => (
              <LaneCard key={name} lane={lanes[name]} winner={winner} decided={decided} />
            ))}
          </div>
        </div>
      )}

      <HotSwapFlow state={state} />
      {(stage === 'swapped' || stage === 'unhealed') && (
        <Outcome state={state} meta={{ ...meta, incidentId }} onPostmortem={() => setPmOpen(true)} />
      )}
    </div>
  )

  return (
    <div className="flex flex-col gap-4">
      <StageStrip state={state} />

      {stage === 'error' && (
        <div role="alert" className="rounded-2xl border border-coral/50 bg-coral/10 p-4 text-sm">
          <div className="font-bold text-coral">Break failed: {state.error}</div>
          <div className="mt-1 text-mute">
            If the model key is missing, open <span className="text-ink">Replays</span>: every saved incident replays offline with no API key.
          </div>
        </div>
      )}

      {stage === 'idle' && idle}

      {active && (
        <>
          <AnimatePresence>
            {injected && (
              <motion.div
                key="infected"
                initial={{ opacity: 0, y: -6 }}
                animate={{ opacity: 1, y: 0 }}
                className={`flex flex-wrap items-center justify-between gap-2 rounded-2xl border px-4 py-3 ${
                  stage === 'injected' ? 'hatch border-coral/60 bg-coral/10' : 'border-line bg-panel2/60'
                }`}
              >
                <span className="flex items-center gap-2.5 text-sm">
                  <span className={`h-2 w-2 rounded-full ${stage === 'injected' ? 'bg-coral pulse-coral' : 'bg-coral/60'}`} />
                  <span className="font-bold">{featureTitle || injected.feature}</span>
                  <span className="text-mute">
                    deployed with {mutant?.planted ? 'your bug' : 'a real bug'} {mutant ? `in ${mutant.path}:${mutant.line}` : ''}
                  </span>
                </span>
                <span className="font-mono text-xs text-mute">live in {fmtMs(injected.t)}</span>
              </motion.div>
            )}
          </AnimatePresence>

          {(() => {
            const memory = state.memory?.count ? state.memory : meta.memory
            if (!memory || !memory.count) return null
            return (
              <motion.div
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                className="rounded-2xl border border-teal/40 bg-teal/5 p-4"
              >
                <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
                  <span className="text-sm font-bold text-teal">
                    Immune memory{' '}
                    <span className="font-normal text-teal/80">
                      · {memory.count} prior verified fix{memory.count === 1 ? '' : 'es'} recalled
                    </span>
                  </span>
                  <span className="text-[12px] text-mute">
                    hints only — the swarm still verifies against the current failures and source
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {memory.recalled.map((m, i) => (
                    <span
                      key={i}
                      className="inline-flex items-center gap-2 rounded-lg border border-line bg-ground/60 px-2.5 py-1.5 text-[11px]"
                    >
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${
                          m.kind === 'exact' ? 'bg-teal/20 text-teal' : 'bg-warn/15 text-warn'
                        }`}
                      >
                        {m.kind}
                      </span>
                      <span className="text-ink">{featureName(m.feature)}</span>
                      <span className="text-mute">
                        · {m.operator} · {m.path}:{m.line}
                      </span>
                      <span className="text-mute/70">→ {m.agent}</span>
                    </span>
                  ))}
                </div>
              </motion.div>
            )
          })()}

          <div className={`grid gap-4 ${wide ? 'lg:grid-cols-12' : ''}`}>
            <div className={wide ? 'lg:col-span-7' : ''}>
              {hasCode ? (
                <CodeSurgery state={theaterState} height={wide ? 452 : 360} />
              ) : (
                <div className="flex h-[200px] items-center justify-center rounded-xl border border-dashed border-line text-sm text-mute">
                  This incident predates saved source.
                </div>
              )}
            </div>
            <div className={`relative overflow-hidden rounded-xl border border-line bg-[radial-gradient(ellipse_at_center,var(--color-scene)_0%,var(--color-ground)_70%)] ${wide ? 'h-[300px] lg:col-span-5 lg:h-auto' : 'h-[300px]'}`}>
              <Immune stage={stage} lanes={lanes} winner={winner} className="absolute inset-0" />
              <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-wrap gap-x-4 gap-y-1 px-4 pb-3 text-[11px] text-mute">
                <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-teal" /> app</span>
                <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-coral" /> bug</span>
                <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-warn" /> patch proposed</span>
                <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-good" /> verified</span>
              </div>
            </div>
          </div>

          {aside ? (
            <div className="grid gap-4 lg:grid-cols-12">
              <div className="lg:col-span-8">{left}</div>
              <div className="flex flex-col gap-4 lg:col-span-4">{aside}</div>
            </div>
          ) : (
            left
          )}
        </>
      )}

      <PostmortemPanel incidentId={incidentId} open={pmOpen} onClose={() => setPmOpen(false)} pr={state.pr || meta.pr} />
    </div>
  )
}
