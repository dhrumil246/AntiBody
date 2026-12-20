import { useEffect, useMemo, useState } from 'react'
import { fetchIncident } from '../lib/api.js'
import { capital, count, useSite } from '../lib/site.js'
import ReplayTheater from './ReplayTheater.jsx'
import { Pill, Wordmark, fmtMs } from './ui.jsx'
import ThemeToggle from './ThemeToggle.jsx'
import BackLink from './BackLink.jsx'

const caption = (st, config) => {
  switch (st.stage) {
    case 'injected':
      return `A real bug goes live on ${st.featureTitle || st.feature} — injected in ${fmtMs(st.injected?.t)}.`
    case 'detected':
      return `Traffic fails. The detector fires at ${fmtMs(st.detected?.t)}.`
    case 'swarm':
      return `${capital(count(config?.agents, 'agent'))} race to write the patch — they never see the tests.`
    case 'verified':
    case 'swapped':
      return `${capital(count(config?.gates, 'gate'))} passed. Traffic hot-swaps to the patch — the feature stays, no rollback.`
    case 'unhealed':
      return 'No candidate passed every gate — rolled back to the previous live version.'
    default:
      return null
  }
}

export default function ReplayBrowser({ incidents = [], initialIncidentId, onHome, onLive }) {
  const { config } = useSite()
  const [feature, setFeature] = useState('all')
  const [outcome, setOutcome] = useState('all')
  const [selected, setSelected] = useState(initialIncidentId || null)
  const [evidence, setEvidence] = useState(null)
  const [loading, setLoading] = useState(false)

  const features = useMemo(
    () => Array.from(new Set(incidents.map((i) => i.feature))).sort(),
    [incidents],
  )

  const filtered = useMemo(
    () =>
      incidents.filter((i) => {
        if (feature !== 'all' && i.feature !== feature) return false
        if (outcome === 'healed' && !i.healed) return false
        if (outcome === 'unhealed' && i.healed) return false
        return true
      }),
    [incidents, feature, outcome],
  )

  useEffect(() => {
    if (initialIncidentId) setSelected(initialIncidentId)
  }, [initialIncidentId])

  useEffect(() => {
    if (!selected) return
    let cancel = false
    setLoading(true)
    fetchIncident(selected)
      .then((d) => {
        if (!cancel) {
          setEvidence(d)
          setLoading(false)
        }
      })
      .catch(() => {
        if (!cancel) setLoading(false)
      })
    return () => {
      cancel = true
    }
  }, [selected])

  return (
    <div className="relative min-h-screen">
      <div className="lab-bg pointer-events-none fixed inset-0" />

      <header className="sticky top-0 z-20 border-b border-line bg-ground/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex shrink-0 items-center gap-2 sm:gap-4">
            <BackLink />
            <button onClick={onHome} className="flex items-center gap-3">
              <Wordmark className="text-base" />
              <span className="hidden text-[10px] uppercase tracking-[0.18em] text-mute sm:inline">
                replay browser
              </span>
            </button>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-[11px] text-mute md:inline">
              offline · no API key needed · from runs/incidents/
            </span>
            <button
              onClick={onLive}
              className="rounded-xl border border-line px-3.5 py-2 text-xs font-bold text-mute transition hover:border-teal/50 hover:text-teal"
            >
              Live demo
            </button>
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className="relative mx-auto grid max-w-7xl gap-5 px-4 py-6 sm:px-6 lg:grid-cols-12">
        <aside className="flex flex-col gap-3 lg:col-span-3">
          <div className="glass rounded-2xl p-3">
            <div className="flex flex-wrap gap-1.5">
              {['all', ...features].map((f) => (
                <button
                  key={f}
                  onClick={() => setFeature(f)}
                  className={`rounded-lg px-2.5 py-1.5 text-[11px] font-bold capitalize transition ${
                    feature === f ? 'bg-teal text-ground' : 'bg-panel2 text-mute hover:text-ink'
                  }`}
                >
                  {f === 'all' ? 'All features' : f.replace('_', ' ')}
                </button>
              ))}
            </div>
            <div className="mt-2 flex gap-1.5">
              {[
                ['all', `All ${incidents.length}`],
                ['healed', 'Healed'],
                ['unhealed', 'Rolled back'],
              ].map(([k, label]) => (
                <button
                  key={k}
                  onClick={() => setOutcome(k)}
                  className={`rounded-lg px-2.5 py-1.5 text-[11px] font-bold transition ${
                    outcome === k
                      ? 'bg-panel2 text-teal ring-1 ring-teal/40'
                      : 'text-mute hover:text-ink'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex max-h-[calc(100vh-220px)] flex-col gap-1.5 overflow-y-auto pr-1">
            {filtered.map((i) => {
              const active = selected === i.id
              const d2s = (i.timings.swapped ?? 0) - (i.timings.detect ?? 0)
              return (
                <button
                  key={i.id}
                  onClick={() => setSelected(i.id)}
                  className={`rounded-xl border p-3 text-left transition ${
                    active
                      ? 'border-teal/60 bg-teal/8 shadow-teal'
                      : 'border-line bg-panel/70 hover:border-line hover:bg-panel2'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-bold">
                      {i.feature_title || i.feature}
                    </span>
                    <Pill tone={i.healed ? 'good' : 'coral'}>
                      {i.healed ? 'healed' : 'rolled'}
                    </Pill>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-mute">
                    <span>{i.operator}</span>
                    <span className="text-mute/60">·</span>
                    <span>{i.file}</span>
                  </div>
                  <div className="mt-1.5 flex items-center gap-3 whitespace-nowrap font-mono text-[11px]">
                    <span className="text-teal">heal {fmtMs(d2s)}</span>
                    <span className="text-mute">
                      {i.failed_requests}/{i.total_requests} 5xx
                    </span>
                    {i.winner && <span className="text-good">{i.winner}</span>}
                  </div>
                </button>
              )
            })}
            {!filtered.length && (
              <div className="rounded-xl border border-dashed border-line p-6 text-center text-xs text-mute">
                No incidents match these filters.
              </div>
            )}
          </div>
        </aside>

        <section className="min-w-0 lg:col-span-9">
          {loading && !evidence && (
            <div className="glass rounded-2xl p-10 text-center text-sm text-mute">
              Loading incident evidence…
            </div>
          )}
          {evidence && (
            <ReplayTheater
              key={evidence.incident?.id || selected}
              evidence={evidence}
              autoPlay
              defaultSpeed={0.6}
              caption={(st) => caption(st, config)}
            />
          )}
          {!evidence && !loading && (
            <div className="glass flex flex-col items-center justify-center gap-3 rounded-2xl px-6 py-20 text-center">
              <div className="font-display text-xl font-bold">Pick an incident to replay it</div>
              <p className="max-w-md text-sm leading-relaxed text-mute">
                Every saved incident in <span className="text-ink">runs/incidents/</span> can be
                replayed here exactly as it happened — the failing samples, every agent's patch,
                the result of every gate, and the winning diff.
              </p>
            </div>
          )}
        </section>
      </main>
    </div>
  )
}
