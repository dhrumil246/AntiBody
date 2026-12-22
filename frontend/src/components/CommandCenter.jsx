import { capital, count } from '../lib/site.js'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { fetchConfig, fetchIncidentWithRetry, pressBreak, recentIncidentEvents, useEventStream } from '../lib/api.js'
import { applyEventsUpTo, liveEventToCanonical } from '../lib/replay.js'
import { sfx } from '../lib/sound.js'
import IncidentTheater, { Immune } from './IncidentTheater.jsx'
import ReplayTheater from './ReplayTheater.jsx'
import Heartbeat from './Heartbeat.jsx'
import CustomerPhone from './CustomerPhone.jsx'
import SoundToggle from './SoundToggle.jsx'
import { Pill, Wordmark, fmtMs } from './ui.jsx'
import ThemeToggle from './ThemeToggle.jsx'
import BackLink from './BackLink.jsx'

const INFECTED = new Set(['injected', 'detected', 'swarm', 'verified'])

export default function CommandCenter({ incidents = [], onHome, onReplays, onPlant, onSelectIncident, autoBreak = false, onIncidentComplete }) {
  const [events, setEvents] = useState(() => recentIncidentEvents().map(liveEventToCanonical).filter(Boolean))
  const [live, setLive] = useState({ rps: 0, total: 0, failed: 0, errRate: 0 })
  const [busy, setBusy] = useState(() => {
    const last = recentIncidentEvents().at(-1)
    return !!last && !['swapped', 'unhealed', 'error', 'pr'].includes(last.stage)
  })
  const [lastDetail, setLastDetail] = useState(null)
  const [scrubbing, setScrubbing] = useState(false)
  const [customer, setCustomer] = useState(null)
  const [served, setServed] = useState({ n: 0, hurt: 0, lastBad: 0 })
  const [config, setConfig] = useState(null)
  const [now, setNow] = useState(Date.now())

  const completeRef = useRef(onIncidentComplete)
  completeRef.current = onIncidentComplete

  useEffect(() => {
    fetchConfig().then(setConfig).catch(() => {})
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const onEvent = useCallback((ev) => {
    if (ev.stage === 'tick') {
      const errRate = ev.total ? (ev.failed / ev.total) * 100 : 0
      setLive({ rps: ev.rps, total: ev.total, failed: ev.failed, errRate })
      return
    }
    if (ev.stage === 'customer') {
      setCustomer(ev)
      setServed((s) => ({ n: s.n + 1, hurt: s.hurt + (ev.ok ? 0 : 1), lastBad: ev.ok ? s.lastBad : Date.now() }))
      return
    }
    const c = liveEventToCanonical(ev)
    if (!c) return
    if (c.type === 'injected') {
      sfx.inject()
      setEvents([c])
      setLastDetail(null)
      setScrubbing(false)
      setBusy(true)
      return
    }
    if (c.type === 'detected') sfx.alarm()
    if (c.type === 'candidate') sfx.candidate()
    if (c.type === 'gates') (c.passed ? sfx.gatePass : sfx.gateFail)()
    if (c.type === 'swapped') sfx.heal()
    if (c.type === 'unhealed') sfx.rollback()
    setEvents((prev) => [...prev, c])
    if (c.type === 'swapped' || c.type === 'unhealed' || c.type === 'error') setBusy(false)
    if (c.type === 'swapped' || c.type === 'unhealed') completeRef.current?.()
    if ((c.type === 'swapped' || c.type === 'unhealed') && c.incident) {
      fetchIncidentWithRetry(c.incident)
        .then((d) => setLastDetail(d))
        .catch(() => {})
    }
  }, [])

  const connected = useEventStream(onEvent)
  const state = useMemo(() => applyEventsUpTo(events, Infinity), [events])
  const autoFired = useRef(false)

  const handleBreak = useCallback(async () => {
    if (busy) return
    setBusy(true)
    try {
      const { status, body } = await pressBreak()
      if (status !== 202 && status !== 409) {
        setBusy(false)
        setEvents((prev) => [...prev, { t: 0, type: 'error', error: body.error || `Break returned HTTP ${status}` }])
      }
    } catch (e) {
      setBusy(false)
      setEvents((prev) => [...prev, { t: 0, type: 'error', error: String(e) }])
    }
  }, [busy])

  useEffect(() => {
    if (autoBreak && !autoFired.current) {
      autoFired.current = true
      handleBreak()
    }
  }, [autoBreak, handleBreak])

  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest?.('input, textarea, [contenteditable]') || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'b' || e.key === 'B') handleBreak()
      if (e.key === 'p' || e.key === 'P') onPlant?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [handleBreak, onPlant])

  const failing = INFECTED.has(state.stage) || now - served.lastBad < 2500
  const aside = [
    <Heartbeat key="pulse" rps={live.rps} errRate={live.errRate} total={live.total} failed={live.failed} failing={failing} />,
    <CustomerPhone key="phone" ev={customer} served={served.n} hurt={served.hurt} />,
  ]
  const noKey = config && !config.has_model_key

  const idle = (
    <div className="grid gap-4 lg:grid-cols-12">
      <div className="relative min-h-[560px] overflow-hidden rounded-2xl border border-line bg-[radial-gradient(ellipse_at_60%_45%,var(--color-scene)_0%,var(--color-ground)_68%)] lg:col-span-8">
        <Immune stage="idle" lanes={{}} interactive className="absolute inset-0" />
        <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-ground via-ground/[var(--wash)] to-transparent p-6 pt-24 sm:p-8 sm:pt-28">
          <h1 className="max-w-xl font-display text-4xl font-bold leading-[1.02] tracking-tight sm:text-5xl">
            Healthy. {capital(count(config?.agents, 'agent'))} on patrol.
          </h1>
          <p className="mt-3 max-w-lg text-sm leading-relaxed text-ink/80">
            Every request on the right is a real customer journey checked against the shop's
            business rules. Ship a deploy with a bug in it and watch the swarm find it.
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button
              onClick={handleBreak}
              disabled={busy}
              className="pulse-coral inline-flex items-center gap-2.5 rounded-2xl bg-coral px-6 py-3.5 font-display text-lg font-bold text-on-coral transition hover:brightness-110 active:scale-[0.98] disabled:opacity-60"
            >
              Break it at random
              <kbd className="rounded-md bg-on-coral/15 px-1.5 font-mono text-xs">B</kbd>
            </button>
            <button
              onClick={onPlant}
              className="inline-flex items-center gap-2.5 rounded-2xl border border-teal/50 bg-teal/8 px-6 py-3.5 font-display text-lg font-bold text-teal transition hover:bg-teal/15"
            >
              Plant your own bug
              <kbd className="rounded-md bg-teal/15 px-1.5 font-mono text-xs">P</kbd>
            </button>
          </div>
          {noKey && (
            <p className="mt-4 max-w-lg text-xs leading-relaxed text-warn">
              No AI key is set, so the swarm cannot write patches and every break will roll back. Add a
              free key to .env (GROQ_API_KEY, for example), or open Replays to watch saved heals offline.
            </p>
          )}
        </div>
      </div>
      <div className="flex flex-col gap-4 lg:col-span-4">{aside}</div>
    </div>
  )

  return (
    <div className="relative min-h-screen">
      <div className="lab-bg pointer-events-none fixed inset-0" />

      <header className="sticky top-0 z-30 border-b border-line bg-ground/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex shrink-0 items-center gap-2 sm:gap-4">
            <BackLink />
            <button onClick={onHome} className="flex items-center gap-3" aria-label="Antibody home">
              <Wordmark className="text-base" />
            </button>
          </div>
          <div className="flex items-center gap-2 sm:gap-3">
            <div className="hidden items-center gap-4 rounded-full border border-line bg-panel/70 px-3 py-1.5 font-mono text-xs tabular-nums lg:flex">
              <span className="text-teal">{live.rps.toFixed(1)} req/s</span>
              <span className="flex items-center gap-1.5 text-mute">
                <span className={`h-1.5 w-1.5 rounded-full ${connected ? 'bg-good' : 'bg-coral blink'}`} />
                {connected ? 'live' : 'reconnecting'}
              </span>
              {config?.pr_repo && <span className="text-mute">PRs → {config.pr_repo}</span>}
            </div>
            <SoundToggle />
            <ThemeToggle />
            <button onClick={onReplays} className="rounded-xl border border-line px-3.5 py-2 text-xs font-bold text-mute transition hover:border-teal/50 hover:text-teal">
              Replays
            </button>
            <button
              onClick={onPlant}
              disabled={busy}
              className="hidden rounded-xl border border-teal/50 px-3.5 py-2 text-xs font-bold text-teal transition hover:bg-teal/10 disabled:opacity-50 sm:block"
            >
              Plant a bug
            </button>
            <button
              onClick={handleBreak}
              disabled={busy}
              className="rounded-xl bg-coral px-4 py-2 text-xs font-bold text-on-coral transition hover:brightness-110 active:scale-[0.98] disabled:cursor-wait disabled:opacity-60 sm:text-sm"
            >
              {busy ? 'Healing…' : 'Break My App'}
            </button>
          </div>
        </div>
      </header>

      <main className="relative mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 sm:px-6">
        {scrubbing && lastDetail ? (
          <>
            <div className="flex items-center justify-between">
              <span className="text-sm font-bold text-teal">Slow-motion replay of the last incident</span>
              <button onClick={() => setScrubbing(false)} className="rounded-lg border border-line px-3 py-1.5 text-xs text-mute transition hover:text-ink">
                Back to live view
              </button>
            </div>
            <ReplayTheater
              evidence={lastDetail}
              autoPlay
              defaultSpeed={0.35}
              caption={(st) =>
                st.stage === 'swapped'
                  ? `Healed in ${fmtMs((st.swapped?.t ?? 0) - (st.detected?.t ?? 0))}. The feature stays.`
                  : st.stage === 'unhealed'
                    ? 'No patch passed every gate. Rolled back.'
                    : null
              }
            />
          </>
        ) : (
          <>
            <IncidentTheater
              state={state}
              aside={aside}
              idle={idle}
              meta={
                lastDetail
                  ? {
                      feature_title: lastDetail.summary?.feature_title,
                      models: lastDetail.models,
                      winner_diff: lastDetail.winner_diff,
                      incidentId: lastDetail.summary?.id,
                      pr: lastDetail.pr ? { status: 'opened', ...lastDetail.pr } : null,
                    }
                  : {}
              }
            />
            {(state.stage === 'swapped' || state.stage === 'unhealed') && lastDetail && (
              <div className="flex flex-wrap gap-3">
                <button
                  onClick={() => setScrubbing(true)}
                  className="rounded-xl border border-teal/40 bg-teal/10 px-4 py-2.5 text-sm font-bold text-teal transition hover:bg-teal/20"
                >
                  Replay this incident in slow motion
                </button>
                <button onClick={onPlant} className="rounded-xl border border-line px-4 py-2.5 text-sm font-bold text-ink transition hover:border-coral/60 hover:text-coral">
                  Plant another bug
                </button>
              </div>
            )}
          </>
        )}

        {incidents.length > 0 && (
          <section className="border-t border-line/70 pt-6">
            <div className="mb-3 flex items-baseline justify-between">
              <h2 className="text-sm font-bold text-ink">Recent incidents</h2>
              <button onClick={onReplays} className="text-xs text-teal hover:underline">
                all {incidents.length} replays
              </button>
            </div>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
              {incidents.slice(0, 8).map((i) => (
                <button
                  key={i.id}
                  onClick={() => onSelectIncident(i.id)}
                  className="flex items-center justify-between gap-2 rounded-xl border border-line bg-panel2/50 px-3 py-2.5 text-left text-xs transition hover:border-teal/40"
                >
                  <span className="min-w-0 truncate">
                    <span className="text-ink">{i.feature_title || i.feature}</span>
                    <span className="text-mute"> · {i.operator}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-2">
                    <span className="font-mono tabular-nums text-mute">{fmtMs(i.timings.swapped - i.timings.detect)}</span>
                    <Pill tone={i.healed ? 'good' : 'coral'}>{i.healed ? 'healed' : 'rolled'}</Pill>
                  </span>
                </button>
              ))}
            </div>
          </section>
        )}
      </main>
    </div>
  )
}
