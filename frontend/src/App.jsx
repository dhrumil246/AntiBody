import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Lenis from 'lenis'
import 'lenis/dist/lenis.css'
import { fetchIncidents, useEventStream } from './lib/api.js'
import Hero from './components/Hero.jsx'
import CommandCenter from './components/CommandCenter.jsx'
import ReplayBrowser from './components/ReplayBrowser.jsx'
import DemoMode from './components/DemoMode.jsx'
import PlantBug from './components/PlantBug.jsx'
import Workspaces from './components/Workspaces.jsx'
import Tour from './components/Tour.jsx'
import { markTourSeen, tourSeen } from './lib/tour.js'

const SHOWCASE = 'inc-1797532372203-41132d'

function readQuery() {
  const p = new URLSearchParams(window.location.search)
  return { demo: p.get('demo') === '1', replay: p.get('replay'), view: p.get('view'), brk: p.get('break') === '1' }
}

function useLenis(view) {
  const lenis = useRef(null)
  useEffect(() => {
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) return
    const l = new Lenis({ lerp: 0.11, smoothWheel: true })
    lenis.current = l
    let raf = 0
    const loop = (t) => {
      l.raf(t)
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => {
      cancelAnimationFrame(raf)
      l.destroy()
      lenis.current = null
    }
  }, [])
  useEffect(() => {
    if (lenis.current) lenis.current.scrollTo(0, { immediate: true })
    else window.scrollTo(0, 0)
  }, [view])
}

export default function App() {
  const q = useMemo(readQuery, [])
  const [view, setView] = useState(() => {
    if (q.demo) return 'demo'
    if (q.replay) return 'replays'
    if (['live', 'replays', 'plant', 'workspaces'].includes(q.view)) return q.view
    return 'home'
  })
  const [incidents, setIncidents] = useState([])
  const [autoBreak, setAutoBreak] = useState(q.view === 'live' && q.brk)
  const [replayId, setReplayId] = useState(q.replay || null)
  const [live, setLive] = useState({ rps: 0, errRate: 0, total: 0, failed: 0 })
  const [touring, setTouring] = useState(() => view === 'home' && !tourSeen())
  useLenis(view)

  const go = useCallback((v, extra = {}) => {
    setAutoBreak(!!extra.autoBreak)
    setView(v)
    const url = new URL(window.location.href)
    url.search = v === 'home' ? '' : `?view=${v}`
    window.history.replaceState(null, '', url)
  }, [])

  const endTour = useCallback(() => {
    markTourSeen()
    setTouring(false)
  }, [])
  const tour = touring && <Tour onView={go} onClose={endTour} />

  const refreshIncidents = useCallback(() => {
    fetchIncidents()
      .then(setIncidents)
      .catch(() => {})
  }, [])

  useEffect(() => {
    refreshIncidents()
  }, [refreshIncidents])

  const onEvent = useCallback((ev) => {
    if (ev.stage === 'tick') {
      setLive({ rps: ev.rps, total: ev.total, failed: ev.failed, errRate: ev.total ? (ev.failed / ev.total) * 100 : 0 })
    }
  }, [])
  useEventStream(onEvent)

  const showcase = useMemo(() => {
    if (!incidents.length) return null
    const preferred = incidents.find((i) => i.id === SHOWCASE)
    if (preferred) return preferred
    const healed = incidents.filter((i) => i.healed)
    healed.sort(
      (a, b) =>
        Math.abs(a.timings.swapped - a.timings.detect - 2622) - Math.abs(b.timings.swapped - b.timings.detect - 2622),
    )
    return healed[0] || incidents[0]
  }, [incidents])

  const stats = useMemo(() => ({ total: incidents.length }), [incidents])

  if (view === 'demo') return <DemoMode onExit={() => go('home')} />

  if (view === 'workspaces') {
    return (
      <>
        <Workspaces onHome={() => go('home')} />
        {tour}
      </>
    )
  }

  if (view === 'plant') {
    return (
      <PlantBug
        onHome={() => go('home')}
        onPlanted={() => go('live')}
        onRandom={() => go('live', { autoBreak: true })}
      />
    )
  }

  if (view === 'live') {
    return (
      <CommandCenter
        incidents={incidents}
        autoBreak={autoBreak}
        onIncidentComplete={refreshIncidents}
        onHome={() => go('home')}
        onReplays={() => go('replays')}
        onPlant={() => go('plant')}
        onSelectIncident={(id) => {
          setReplayId(id)
          go('replays')
        }}
      />
    )
  }

  if (view === 'replays') {
    return (
      <ReplayBrowser
        incidents={incidents}
        initialIncidentId={replayId}
        onHome={() => go('home')}
        onLive={() => go('live')}
      />
    )
  }

  return (
    <>
      <Hero
        live={live}
        stats={stats}
        showcase={showcase}
        onBreak={() => go('live', { autoBreak: true })}
        onPlant={() => go('plant')}
        onWorkspaces={() => go('workspaces')}
        onTour={() => setTouring(true)}
        onWatchReplay={() => {
          setReplayId(showcase?.id || null)
          go('replays')
        }}
        onBrowse={() => {
          setReplayId(null)
          go('replays')
        }}
      />
      {tour}
    </>
  )
}
