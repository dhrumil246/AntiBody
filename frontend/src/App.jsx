import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Lenis from 'lenis'
import 'lenis/dist/lenis.css'
import { fetchConfig, fetchExample, fetchIncidents, fetchStats, useEventStream } from './lib/api.js'
import { SiteContext, typicalIncident } from './lib/site.js'
import ExamplePage from './components/ExamplePage.jsx'
import { accountOf, viewFrom } from './lib/account.js'
import Landing from './components/Landing.jsx'
import AuthPage from './components/AuthPage.jsx'
import Hero from './components/Hero.jsx'
import CommandCenter from './components/CommandCenter.jsx'
import ReplayBrowser from './components/ReplayBrowser.jsx'
import DemoMode from './components/DemoMode.jsx'
import PlantBug from './components/PlantBug.jsx'
import Workspaces from './components/Workspaces.jsx'
import Tour from './components/Tour.jsx'
import { markTourSeen, tourSeen } from './lib/tour.js'

function readQuery() {
  const p = new URLSearchParams(window.location.search)
  return { replay: p.get('replay'), view: viewFrom(window.location.search), brk: p.get('break') === '1' }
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
  const [view, setView] = useState(q.view)
  const [account, setAccount] = useState(() => accountOf(null))
  const [incidents, setIncidents] = useState([])
  const [autoBreak, setAutoBreak] = useState(q.view === 'live' && q.brk)
  const [replayId, setReplayId] = useState(q.replay || null)
  const [live, setLive] = useState({ rps: 0, errRate: 0, total: 0, failed: 0 })
  const [touring, setTouring] = useState(() => view === 'home' && !tourSeen())
  const [config, setConfig] = useState(null)
  const [benchmarks, setBenchmarks] = useState([])
  const [example, setExample] = useState(null)
  // How many of our own pages the browser's Back button can still return to.
  const [depth, setDepth] = useState(() => window.history.state?.depth || 0)
  useLenis(view)

  const go = useCallback((v, extra = {}) => {
    setAutoBreak(!!extra.autoBreak)
    setView(v)
    const url = new URL(window.location.href)
    url.search = v === 'home' ? '' : `?view=${v}`
    if (url.href === window.location.href) return
    // A page nobody chose (a redirect, a tour step) must not catch the Back button.
    const at = window.history.state?.depth || 0
    const next = extra.replace ? at : at + 1
    if (extra.replace) window.history.replaceState({ depth: next }, '', url)
    else window.history.pushState({ depth: next }, '', url)
    setDepth(next)
  }, [])
  const show = useCallback((v) => go(v, { replace: true }), [go])

  useEffect(() => {
    const back = () => {
      setAutoBreak(false)
      setDepth(window.history.state?.depth || 0)
      setView(viewFrom(window.location.search))
    }
    window.addEventListener('popstate', back)
    return () => window.removeEventListener('popstate', back)
  }, [])

  // Asked again on each page, as a sign-in can end while the page is open.
  useEffect(() => {
    let off = false
    fetchConfig()
      .then((c) => {
        if (off) return
        setConfig(c)
        setAccount(accountOf(c))
      })
      .catch(() => {})
    return () => {
      off = true
    }
  }, [view])
  useEffect(() => {
    fetchStats().then((s) => setBenchmarks(s.benchmarks)).catch(() => {})
  }, [])
  // The example is checked again now and then, so pages that show it ask each time.
  useEffect(() => {
    if (view === 'home' || view === 'example') fetchExample().then(setExample).catch(() => {})
  }, [view])
  // Breaking the shop uses the AI key, so a hosted Antibody asks who you are first.
  const breakIt = () => (account.ready && !account.signedIn ? go('signin') : go('live', { autoBreak: true }))

  const endTour = useCallback(() => {
    markTourSeen()
    setTouring(false)
  }, [])
  const tour = touring && <Tour onView={show} onClose={endTour} />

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

  const showcase = useMemo(() => typicalIncident(incidents), [incidents])

  const stats = useMemo(() => ({ total: incidents.length }), [incidents])

  const site = useMemo(
    () => ({
      config,
      benchmarks,
      example,
      showcase,
      back: depth > 0 ? () => window.history.back() : view === 'home' ? null : () => show('home'),
    }),
    [config, benchmarks, example, showcase, depth, view, show],
  )
  return <SiteContext.Provider value={site}>{page()}</SiteContext.Provider>

  function page() {
    if (view === 'demo') return <DemoMode onExit={() => go('home')} />

    if (view === 'workspaces') {
      return (
        <>
          <Workspaces
            onHome={() => go('home')}
            onSignIn={() => {
              setAccount({ ...account, login: null, signedIn: false })
              show('signin')
            }}
          />
          {tour}
        </>
      )
    }

    if (view === 'plant') {
      return (
        <PlantBug
          onHome={() => go('home')}
          onPlanted={() => go('live')}
          onRandom={breakIt}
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

    if (view === 'example') return <ExamplePage account={account} onHome={() => go('home')} onGo={go} />

    if (view === 'signin' || view === 'signup') {
      return (
        <>
          <AuthPage mode={view} account={account} onHome={() => go('home')} onGo={go} />
          {tour}
        </>
      )
    }

    if (view === 'home') {
      return (
        <>
          <Landing
            account={account}
            onGo={go}
            onTour={() => setTouring(true)}
            onReplay={() => {
              setReplayId(showcase?.id || null)
              go('replays')
            }}
          />
          {tour}
        </>
      )
    }

    return (
      <>
        <Hero
          live={live}
          stats={stats}
          showcase={showcase}
          account={account}
          onGo={go}
          onBreak={breakIt}
          onPlant={() => go('plant')}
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
}
