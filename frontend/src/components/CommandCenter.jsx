import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { fetchIncidentWithRetry, pressBreak, useEventStream } from '../lib/api.js'
import { applyEventsUpTo, liveEventToCanonical } from '../lib/replay.js'
import IncidentTheater from './IncidentTheater.jsx'
import ReplayTheater from './ReplayTheater.jsx'
import TrafficChart from './TrafficChart.jsx'
import { Pill, Wordmark, fmtMs } from './ui.jsx'

const GATES = [
  ['V1', 'edits apply · app starts'],
  ['V2', 'public tests pass'],
  ['V3', 'failing journeys replay'],
  ['V4', 'feature tests pass'],
  ['V5', 'held-out tests pass'],
]

export default function CommandCenter({ incidents = [], onHome, onReplays, onSelectIncident, autoBreak = false, onIncidentComplete }) {
  const [events, setEvents] = useState([])
  const [live, setLive] = useState({ rps: 0, total: 0, failed: 0, errRate: 0 })
  const [history, setHistory] = useState([])
  const [busy, setBusy] = useState(false)
  const [lastDetail, setLastDetail] = useState(null)
  const [scrubbing, setScrubbing] = useState(false)
  const prevFailed = useRef(0)

  const completeRef = useRef(onIncidentComplete)
  completeRef.current = onIncidentComplete

  const onEvent = useCallback((ev) => {
    if (ev.stage === 'tick') {
      const failedDelta = Math.max(0, ev.failed - prevFailed.current)
      prevFailed.current = ev.failed
      const errRate = ev.total ? (ev.failed / ev.total) * 100 : 0
      setLive({ rps: ev.rps, total: ev.total, failed: ev.failed, errRate })
      setHistory((h) => [...h.slice(-89), { rps: ev.rps, failedDelta }])
      return
    }
    const c = liveEventToCanonical(ev)
    if (!c) return
    if (c.type === 'injected') {
      setEvents([c])
      setLastDetail(null)
      setScrubbing(false)
      setBusy(true)
      return
    }
    setEvents((prev) => [...prev, c])
    if (c.type === 'swapped' || c.type === 'unhealed' || c.type === 'error') {
      setBusy(false)
    }
    if (c.type === 'swapped' || c.type === 'unhealed') {
      completeRef.current?.()
    }
    if (c.type === 'swapped' && c.incident) {
      fetchIncidentWithRetry(c.incident)
        .then((d) => setLastDetail(d))
        .catch(() => {})
    }
  }, [])

  const connected = useEventStream(onEvent)
  const state = useMemo(() => applyEventsUpTo(events, Infinity), [events])
  const autoFired = useRef(false)

  useEffect(() => {
    if (autoBreak && !autoFired.current) {
      autoFired.current = true
      handleBreak()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoBreak])

  const handleBreak = async () => {
    if (busy) return
    setBusy(true)
    try {
      const { status } = await pressBreak()
      if (status !== 202 && status !== 409) {
        setBusy(false)
        setEvents((prev) => [
          ...prev,
          { t: 0, type: 'error', error: `Break returned HTTP ${status}` },
        ])
      }
    } catch (e) {
      setBusy(false)
      setEvents((prev) => [...prev, { t: 0, type: 'error', error: String(e) }])
    }
  }

  return (
    <div className="relative min-h-screen">
      <div className="lab-bg pointer-events-none fixed inset-0" />

      <header className="sticky top-0 z-20 border-b border-line bg-ground/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <button onClick={onHome} className="flex items-center gap-3">
            <Wordmark className="text-base" />
            <span className="hidden text-[10px] uppercase tracking-[0.18em] text-mute sm:inline">
              command center
            </span>
          </button>

          <div className="flex items-center gap-3">
            <div className="hidden items-center gap-4 rounded-full border border-line bg-panel/70 px-3 py-1.5 font-mono text-xs md:flex">
              <span className="text-teal">{live.rps.toFixed(1)} req/s</span>
              <span className={live.errRate > 0.5 ? 'text-coral' : 'text-mute'}>
                {live.errRate.toFixed(2)}% err
              </span>
              <span className="flex items-center gap-1.5 text-mute">
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    connected ? 'bg-good' : 'bg-coral blink'
                  }`}
                />
                {connected ? 'live' : 'reconnecting'}
              </span>
            </div>
            <button
              onClick={onReplays}
              className="rounded-xl border border-line px-3.5 py-2 text-xs font-bold text-mute transition hover:border-teal/50 hover:text-teal"
            >
              Replays
            </button>
            <button
              onClick={handleBreak}
              disabled={busy}
              className="rounded-xl bg-coral px-4 py-2 text-xs font-bold text-[#14060a] transition hover:brightness-110 active:scale-[0.98] disabled:cursor-wait disabled:opacity-60 sm:text-sm"
            >
              {busy ? 'Healing…' : 'Break My App'}
            </button>
          </div>
        </div>
      </header>

      <main className="relative mx-auto grid max-w-7xl gap-5 px-4 py-6 sm:px-6 lg:grid-cols-12">
        <section className="flex flex-col gap-4 lg:col-span-8">
          {scrubbing && lastDetail ? (
            <>
              <div className="flex items-center justify-between">
                <span className="text-[10px] uppercase tracking-[0.18em] text-teal">
                  slow-motion replay · last incident
                </span>
                <button
                  onClick={() => setScrubbing(false)}
                  className="rounded-lg border border-line px-3 py-1.5 text-xs text-mute transition hover:text-ink"
                >
                  Back to live view
                </button>
              </div>
              <ReplayTheater
                evidence={lastDetail}
                autoPlay
                defaultSpeed={0.5}
                caption={(st) =>
                  st.stage === 'swapped'
                    ? `Healed in ${fmtMs((st.swapped?.t ?? 0) - (st.detected?.t ?? 0))} — the feature stays.`
                    : st.stage === 'unhealed'
                      ? 'No patch passed all five gates — rolled back.'
                      : null
                }
              />
            </>
          ) : (
            <>
              <IncidentTheater
                state={state}
                meta={
                  lastDetail
                    ? {
                        feature_title: lastDetail.summary?.feature_title,
                        operator: lastDetail.summary?.operator,
                        file: lastDetail.summary?.file,
                        models: lastDetail.models,
                        winner_diff: lastDetail.winner_diff,
                      }
                    : {}
                }
              />
              {state.stage === 'swapped' && lastDetail && (
                <button
                  onClick={() => setScrubbing(true)}
                  className="self-start rounded-xl border border-teal/40 bg-teal/10 px-4 py-2.5 text-sm font-bold text-teal transition hover:bg-teal/20"
                >
                  ↺ Replay this heal in slow motion
                </button>
              )}
            </>
          )}
        </section>

        <aside className="flex flex-col gap-4 lg:col-span-4">
          <TrafficChart
            history={history}
            rps={live.rps}
            errRate={live.errRate}
            total={live.total}
            failed={live.failed}
          />

          <div className="glass rounded-2xl p-4">
            <div className="mb-2.5 text-[10px] uppercase tracking-[0.16em] text-mute">
              the five gates
            </div>
            <div className="flex flex-col gap-1.5">
              {GATES.map(([k, label]) => (
                <div key={k} className="flex items-center gap-2.5 text-xs">
                  <span className="flex h-6 w-8 items-center justify-center rounded-md border border-teal/40 bg-teal/10 text-[10px] font-bold text-teal">
                    {k}
                  </span>
                  <span className="text-ink/85">{label}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="glass rounded-2xl p-4">
            <div className="mb-2.5 flex items-center justify-between">
              <span className="text-[10px] uppercase tracking-[0.16em] text-mute">
                recent incidents
              </span>
              <button onClick={onReplays} className="text-[11px] text-teal hover:underline">
                all {incidents.length} →
              </button>
            </div>
            <div className="flex flex-col divide-y divide-line/70">
              {incidents.slice(0, 7).map((i) => (
                <button
                  key={i.id}
                  onClick={() => onSelectIncident(i.id)}
                  className="flex items-center justify-between gap-2 py-2 text-left text-xs transition hover:text-teal"
                >
                  <span className="truncate">
                    <span className="text-mute">{i.feature_title || i.feature}</span>
                    <span className="text-mute/70"> · {i.operator}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-2">
                    <span className="font-mono text-mute">
                      {fmtMs(i.timings.swapped - i.timings.detect)}
                    </span>
                    <Pill tone={i.healed ? 'good' : 'coral'}>{i.healed ? 'healed' : 'rolled'}</Pill>
                  </span>
                </button>
              ))}
              {!incidents.length && (
                <div className="py-2 text-xs text-mute">No saved incidents yet.</div>
              )}
            </div>
          </div>
        </aside>
      </main>
    </div>
  )
}
