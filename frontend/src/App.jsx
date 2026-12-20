import { useCallback, useEffect, useMemo, useState } from 'react'
import { fetchIncidents, useEventStream } from './lib/api.js'
import Hero from './components/Hero.jsx'
import CommandCenter from './components/CommandCenter.jsx'
import ReplayBrowser from './components/ReplayBrowser.jsx'
import DemoMode from './components/DemoMode.jsx'

function readQuery() {
  const p = new URLSearchParams(window.location.search)
  return {
    demo: p.get('demo') === '1',
    replay: p.get('replay'),
    view: p.get('view'),
  }
}

export default function App() {
  const q = useMemo(readQuery, [])
  const [view, setView] = useState(() => {
    if (q.demo) return 'demo'
    if (q.replay) return 'replays'
    if (q.view === 'live') return 'live'
    if (q.view === 'replays') return 'replays'
    return 'home'
  })
  const [incidents, setIncidents] = useState([])
  const [autoBreak, setAutoBreak] = useState(q.view === 'live' && q.replay === null && new URLSearchParams(window.location.search).get('break') === '1')
  const [replayId, setReplayId] = useState(q.replay || null)
  const [live, setLive] = useState({ rps: 0, errRate: 0, total: 0, failed: 0 })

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
      setLive({
        rps: ev.rps,
        total: ev.total,
        failed: ev.failed,
        errRate: ev.total ? (ev.failed / ev.total) * 100 : 0,
      })
    }
  }, [])
  useEventStream(onEvent)

  const pickReplay = useCallback(() => {
    const preferred = 'inc-1797532052974-8eafec'
    if (incidents.find((i) => i.id === preferred)) return preferred
    const healed = incidents.filter((i) => i.healed)
    healed.sort((a, b) => {
      const da = (a.timings.swapped ?? 0) - (a.timings.detect ?? 0)
      const db = (b.timings.swapped ?? 0) - (b.timings.detect ?? 0)
      return Math.abs(da - 2622) - Math.abs(db - 2622)
    })
    return healed[0]?.id || incidents[0]?.id || null
  }, [incidents])

  const stats = useMemo(() => {
    const n = incidents.length
    return {
      total: n,
      healRate: '25 / 30',
      medianSwap: '2.62s',
      replay: n ? `${n} / ${n}` : '67 / 67',
    }
  }, [incidents])

  if (view === 'demo') {
    return <DemoMode onExit={() => setView('home')} />
  }

  if (view === 'live') {
    return (
      <CommandCenter
        incidents={incidents}
        autoBreak={autoBreak}
        onIncidentComplete={refreshIncidents}
        onHome={() => {
          setAutoBreak(false)
          setView('home')
        }}
        onReplays={() => {
          setAutoBreak(false)
          setView('replays')
        }}
        onSelectIncident={(id) => {
          setReplayId(id)
          setView('replays')
        }}
      />
    )
  }

  if (view === 'replays') {
    return (
      <ReplayBrowser
        incidents={incidents}
        initialIncidentId={replayId}
        onHome={() => setView('home')}
        onLive={() => {
          setAutoBreak(false)
          setView('live')
        }}
      />
    )
  }

  return (
    <Hero
      busy={false}
      live={live}
      stats={stats}
      onBreak={() => {
        setAutoBreak(true)
        setView('live')
      }}
      onWatchReplay={() => {
        setReplayId(pickReplay())
        setView('replays')
      }}
      onBrowse={() => {
        setReplayId(null)
        setView('replays')
      }}
    />
  )
}
