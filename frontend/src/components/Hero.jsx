import { motion } from 'motion/react'
import Background from './Background.jsx'
import { Wordmark } from './ui.jsx'

function Ticker({ label, value, tone = 'ink', live = false }) {
  return (
    <div className="glass flex flex-col justify-between gap-1.5 rounded-xl px-4 py-3">
      <span className="whitespace-nowrap text-[10px] uppercase tracking-[0.14em] text-mute">
        {label}
      </span>
      <span className={`whitespace-nowrap font-mono text-xl font-bold ${tone}`}>
        {value}
        {live && <span className="blink ml-1.5 inline-block h-1.5 w-1.5 rounded-full bg-teal align-middle" />}
      </span>
    </div>
  )
}

const STEPS = [
  ['01', 'Inject', 'A real mutant bug goes live on a feature deploy.'],
  ['02', 'Detect', 'Business invariants fail on live traffic.'],
  ['03', 'Swarm', '8 agents race patches — they never see the tests.'],
  ['04', 'Heal', 'Five gates pass. Traffic hot-swaps. Feature kept.'],
]

export default function Hero({ onBreak, onWatchReplay, onBrowse, busy, live, stats }) {
  const errTone = live.errRate > 0.5 ? 'text-coral text-glow-coral' : 'text-teal'
  return (
    <div className="relative min-h-screen overflow-hidden">
      <Background alert={live.errRate > 0.5} />
      <div className="lab-bg pointer-events-none absolute inset-0" />
      <div className="scanline pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-teal/60 to-transparent" />

      <div className="relative mx-auto flex min-h-screen w-full max-w-6xl flex-col px-6 pb-10 pt-6 sm:px-10">
        <header className="flex items-center justify-between">
          <Wordmark className="text-lg" />
          <nav className="flex items-center gap-6 text-xs uppercase tracking-[0.14em] text-mute">
            <button onClick={onBrowse} className="transition hover:text-teal">
              Replays
            </button>
            <span className="hidden sm:inline">Fireworks Nexus · Indie</span>
          </nav>
        </header>

        <main className="flex flex-1 flex-col justify-center py-12">
          <motion.div
            initial={{ opacity: 0, y: 18 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5 }}
            className="max-w-4xl"
          >
            <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-line bg-panel/70 px-3 py-1 text-[11px] uppercase tracking-[0.16em] text-mute">
              <span className="h-1.5 w-1.5 rounded-full bg-teal shadow-[0_0_8px_#5eead4]" />
              An immune system for your deploy
            </div>

            <h1 className="font-display text-[clamp(3rem,8vw,6.5rem)] font-bold leading-[0.95] tracking-tight">
              Break it.
              <br />
              <span className="text-teal text-glow-teal">Watch it heal.</span>
            </h1>

            <p className="mt-7 max-w-2xl text-base leading-relaxed text-ink/85 sm:text-lg">
              Your deploy broke at 2am. Antibody caught it from live traffic, had a swarm of
              eight ultra-fast agents write the patch, proved it through five gates — including
              tests the agents never saw — and hot-swapped it in front of traffic.{' '}
              <span className="text-ink">2.62s. No rollback.</span>
            </p>

            <div className="mt-9 flex flex-wrap items-center gap-4">
              <button
                onClick={onBreak}
                disabled={busy}
                className="pulse-coral group relative inline-flex items-center gap-3 rounded-2xl bg-coral px-8 py-4 font-display text-xl font-bold text-[#14060a] transition hover:brightness-110 active:scale-[0.98] disabled:cursor-wait disabled:opacity-60"
              >
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M13 2 4.5 13.5H11L10 22l8.5-11.5H12L13 2Z" fill="currentColor" />
                </svg>
                {busy ? 'Breaking the app…' : 'Break My App'}
              </button>
              <button
                onClick={onWatchReplay}
                className="inline-flex items-center gap-2.5 rounded-2xl border border-teal/40 bg-teal/8 px-6 py-4 text-sm font-bold text-teal transition hover:bg-teal/15"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M8 5v14l11-7-11-7Z" />
                </svg>
                Watch a replay
              </button>
              <button
                onClick={onBrowse}
                className="text-sm text-mute underline-offset-4 transition hover:text-ink hover:underline"
              >
                Browse {stats.total} incidents
              </button>
            </div>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, delay: 0.15 }}
            className="mt-12 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5"
          >
            <Ticker label="requests / s" value={live.rps ? live.rps.toFixed(1) : '40.0'} live />
            <Ticker
              label="error rate"
              value={(live.errRate ?? 0).toFixed(2) + '%'}
              tone={errTone}
              live
            />
            <Ticker label="healed · fast" value={stats.healRate} />
            <Ticker label="median swap" value={stats.medianSwap} tone="text-teal" />
            <Ticker label="offline replay" value={stats.replay} />
          </motion.div>
        </main>

        <footer className="border-t border-line/70 pt-6">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {STEPS.map(([n, title, body]) => (
              <div key={n} className="flex gap-3">
                <span className="font-mono text-xs text-teal/80">{n}</span>
                <div>
                  <div className="font-display text-sm font-bold">{title}</div>
                  <div className="mt-0.5 text-xs leading-relaxed text-mute">{body}</div>
                </div>
              </div>
            ))}
          </div>
          <div className="mt-5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-mute">
            <span>
              Every number is measured: runs/report/bench.md · runs/incidents/
            </span>
            <span>python -m antibody up</span>
          </div>
        </footer>
      </div>
    </div>
  )
}
