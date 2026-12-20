import { useEffect, useRef, useState } from 'react'
import { motion, AnimatePresence } from 'motion/react'
import { fetchIncident, fetchIncidents } from '../lib/api.js'
import ReplayTheater from './ReplayTheater.jsx'
import { Pill, Wordmark, fmtMs } from './ui.jsx'

const PREFERRED = 'inc-1797532372203-41132d'

function pickIncident(list) {
  if (list.find((i) => i.id === PREFERRED)) return PREFERRED
  const healed = list.filter((i) => i.healed)
  healed.sort((a, b) => {
    const da = (a.timings.swapped ?? 0) - (a.timings.detect ?? 0)
    const db = (b.timings.swapped ?? 0) - (b.timings.detect ?? 0)
    return Math.abs(da - 2622) - Math.abs(db - 2622)
  })
  return healed[0]?.id || list[0]?.id
}

function demoCaption(st, _playhead, tl) {
  switch (st.stage) {
    case 'idle':
      return `0 / A real bug is about to go live on ${tl?.title || 'a feature deploy'}.`
    case 'injected':
      return `1 / A real bug goes live on ${st.featureTitle || st.feature}${
        st.memory?.count
          ? ` — immune memory recalls ${st.memory.count} prior verified fix${st.memory.count === 1 ? '' : 'es'}`
          : ''
      }.`
    case 'detected':
      return `2 / Live traffic fails — detected in ${fmtMs((st.detected?.t ?? 0) - (st.injected?.t ?? 0))}.`
    case 'swarm':
      return '3 / Eight ultra-fast agents race to write the patch — they never see the tests.'
    case 'verified':
      return '4 / Five gates: edits apply, public tests, failing journeys replay, feature tests, held-out tests.'
    case 'swapped':
      return `5 / Hot-swap in ${fmtMs((st.swapped?.t ?? 0) - (st.detected?.t ?? 0))} detect→swap. The feature stays. No rollback.`
    case 'unhealed':
      return 'No candidate passed all five gates — rolled back to the previous live version.'
    default:
      return null
  }
}

function Intro() {
  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.5 }}
      className="flex min-h-screen flex-col items-center justify-center px-6 text-center"
    >
      <div className="mb-6 text-[11px] uppercase tracking-[0.24em] text-mute">
        Antibody · Break My App
      </div>
      <h1 className="font-display text-[clamp(3rem,9vw,7rem)] font-bold leading-[0.95] tracking-tight">
        Break it.
        <br />
        <span className="text-teal text-glow-teal">Watch it heal.</span>
      </h1>
      <p className="mt-8 max-w-2xl text-lg text-ink/85">
        Your deploy broke at 2am. It already fixed itself, in seconds, with no rollback.
      </p>
      <div className="mt-10 flex items-center gap-2 text-xs uppercase tracking-[0.18em] text-mute">
        <span className="h-1.5 w-1.5 rounded-full bg-teal shadow-[0_0_8px_var(--color-teal)]" />
        replaying a real saved incident
      </div>
    </motion.div>
  )
}

function Proof({ incident }) {
  const d2s = incident ? (incident.timings.swapped ?? 0) - (incident.timings.detect ?? 0) : 2622
  return (
    <motion.div
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.45 }}
      className="flex min-h-screen flex-col items-center justify-center px-6 text-center"
    >
      <Wordmark className="text-4xl sm:text-5xl" />
      <div className="mt-3 text-sm uppercase tracking-[0.2em] text-mute">
        an immune system for your deploy
      </div>

      <div className="mt-10 grid w-full max-w-4xl grid-cols-1 gap-4 sm:grid-cols-3">
        {[
          ['57 / 60', 'healed · latest benchmark'],
          [fmtMs(d2s), 'this incident · detect→swap'],
          ['136 / 136', 'incidents replay offline'],
        ].map(([num, label], i) => (
          <motion.div
            key={label}
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.25 + i * 0.18, duration: 0.35 }}
            className="glass rounded-2xl px-6 py-7"
          >
            <div className={`font-mono text-4xl font-bold ${i === 1 ? 'text-teal' : ''}`}>
              {num}
            </div>
            <div className="mt-2 text-xs text-mute">{label}</div>
          </motion.div>
        ))}
      </div>

      <div className="mt-10 flex flex-col items-center gap-4">
        <div className="rounded-xl border border-line bg-panel2 px-5 py-3 font-mono text-lg font-bold">
          <span className="text-teal">$</span> python -m antibody up
        </div>
        <div className="inline-flex items-center gap-2 rounded-2xl bg-coral px-7 py-3.5 font-display text-lg font-bold text-on-coral">
          Break My App
        </div>
        <div className="text-xs text-mute">Break it. Watch it heal.</div>
      </div>
    </motion.div>
  )
}

export default function DemoMode({ onExit }) {
  const [phase, setPhase] = useState('intro')
  const [incident, setIncident] = useState(null)
  const [evidence, setEvidence] = useState(null)
  const [error, setError] = useState(null)
  const timerRef = useRef(null)

  useEffect(() => {
    let cancel = false
    ;(async () => {
      try {
        const list = await fetchIncidents()
        if (!list.length) throw new Error('no saved incidents')
        // prefer the newest healed incident that carries immune memory + gate details
        const newest = list
          .filter((i) => i.healed && i.failed_requests > 0)
          .sort((a, b) => (b.detected_at ?? 0) - (a.detected_at ?? 0))
          .slice(0, 5)
        let chosen = null
        for (const item of newest) {
          try {
            const d = await fetchIncident(item.id)
            if (d.memory && d.memory.length && d.sources && Object.keys(d.sources).length) {
              chosen = { item, detail: d }
              break
            }
          } catch {
            /* skip */
          }
        }
        if (!chosen) {
          const id = pickIncident(list)
          chosen = { item: list.find((i) => i.id === id), detail: await fetchIncident(id) }
        }
        if (!cancel) {
          setIncident(chosen.item)
          setEvidence(chosen.detail)
        }
      } catch (e) {
        if (!cancel) setError(String(e))
      }
    })()
    return () => {
      cancel = true
    }
  }, [])

  useEffect(() => {
    if (phase === 'intro' && evidence) {
      timerRef.current = setTimeout(() => setPhase('replay'), 3200)
      return () => clearTimeout(timerRef.current)
    }
    if (phase === 'proof') {
      timerRef.current = setTimeout(() => setPhase('intro'), 8000)
      return () => clearTimeout(timerRef.current)
    }
  }, [phase, evidence])

  return (
    <div className="relative min-h-screen">
      <div className="lab-bg pointer-events-none fixed inset-0" />
      <div className="fixed right-4 top-4 z-50 flex items-center gap-2">
        <Pill tone="teal">demo mode</Pill>
        <button
          onClick={onExit}
          className="rounded-lg border border-line bg-panel/80 px-3 py-1.5 text-xs text-mute transition hover:text-ink"
        >
          Exit demo
        </button>
      </div>

      {error && (
        <div className="flex min-h-screen items-center justify-center px-6 text-center text-sm text-coral">
          Demo needs saved incidents in runs/incidents/ — {error}
        </div>
      )}

      <AnimatePresence mode="wait">
        {phase === 'intro' && <Intro key="intro" />}
        {phase === 'replay' && evidence && (
          <motion.div
            key="replay"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.35 }}
            className="mx-auto max-w-7xl px-4 pb-8 pt-16 sm:px-6"
          >
            <ReplayTheater
              evidence={evidence}
              autoPlay
              defaultSpeed={0.55}
              caption={demoCaption}
              onEnd={() => setTimeout(() => setPhase('proof'), 1600)}
            />
          </motion.div>
        )}
        {phase === 'replay' && !evidence && !error && (
          <div className="flex min-h-screen items-center justify-center text-sm text-mute">
            Loading evidence…
          </div>
        )}
        {phase === 'proof' && <Proof key="proof" incident={incident} />}
      </AnimatePresence>
    </div>
  )
}
