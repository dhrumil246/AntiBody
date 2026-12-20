import { motion } from 'motion/react'
import { Immune } from './IncidentTheater.jsx'
import TwoAM from './TwoAM.jsx'
import SoundToggle from './SoundToggle.jsx'
import { Wordmark } from './ui.jsx'
import ThemeToggle from './ThemeToggle.jsx'

// measured, n=30 per model, seed 1, same deploys. Windows run: runs/report/bench.md (after the
// verifier-port fix). macOS run: runs/report/bench-macos.md (before it; faster process start-up).
const BENCH = [
  { model: 'nexus', note: 'ultra-fast', run: 'Windows, latest', healed: '28 / 30', first: '7.20s', swap: '12.98s', d2s: '7.08s', failed: '975 of 9,716' },
  { model: 'firerouter', note: 'standard', run: 'Windows, latest', healed: '29 / 30', first: '8.16s', swap: '13.40s', d2s: '7.61s', failed: '797 of 9,362' },
  { model: 'nexus', note: 'ultra-fast', run: 'macOS, earlier', healed: '25 / 30', first: '2.90s', swap: '4.17s', d2s: '2.62s', failed: '848 of 17,348' },
  { model: 'firerouter', note: 'standard', run: 'macOS, earlier', healed: '27 / 30', first: '2.83s', swap: '4.76s', d2s: '2.97s', failed: '1,503 of 25,717' },
]

const PIPE = [
  ['Live traffic', 'Eight customer journeys at 40 a second, checked against business rules recomputed outside the shop.'],
  ['Detector', 'Fires on three failed checks inside one second, with the failing requests and the log tail.'],
  ['Eight agents', 'Each gets the failing requests and the current source. Never the diff, the history or the tests.'],
  ['Five gates', 'Every candidate patch runs the gauntlet below. Three at a time; the first to pass wins.'],
  ['Hot swap', 'The proxy points traffic at the verified app. The broken process stops. The feature stays.'],
]

const GATES = [
  ['V1', 'The edits apply and the patched app starts', 'Edits outside shop/ are refused before any code runs.'],
  ['V2', 'The public test suite passes', ''],
  ['V3', 'The requests that failed now pass', 'Replayed with the same seeds against every invariant.'],
  ['V4', "The deployed feature's own tests pass", 'A patch that deletes the feature fails here. That is what beats rollback.'],
  ['V5', 'Held-out tests pass', 'Tests the agents never saw, and that never chose which bugs to inject.'],
]

function Reveal({ children, delay = 0, className = '' }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 22 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '-12% 0px' }}
      transition={{ duration: 0.7, delay, ease: [0.16, 1, 0.3, 1] }}
      className={className}
    >
      {children}
    </motion.div>
  )
}

export default function Hero({ onBreak, onPlant, onWorkspaces, onTour, onWatchReplay, onBrowse, live, stats, showcase }) {
  const alert = live.errRate > 0.5
  return (
    <div className="relative">
      {/* ---------- first viewport ---------- */}
      <section className="relative min-h-screen overflow-hidden">
        <div className="lab-bg pointer-events-none absolute inset-0" />
        <Immune stage="idle" alert={alert} interactive distance={8.2} className="absolute inset-0 opacity-40 md:left-[44%] md:opacity-100" />
        <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(90deg,var(--color-ground)_0%,color-mix(in_srgb,var(--color-ground)_86%,transparent)_34%,transparent_70%)]" />

        <div className="relative mx-auto flex min-h-screen w-full max-w-6xl flex-col px-6 pb-10 pt-6 sm:px-10">
          <header className="flex items-center justify-between">
            <Wordmark className="text-lg" />
            <nav className="flex items-center gap-5 text-sm text-mute">
              <button onClick={onTour} className="hidden transition hover:text-teal sm:block">
                Take the tour
              </button>
              <button onClick={onWorkspaces} className="font-bold text-teal transition hover:text-ink">
                Check my code
              </button>
              <button onClick={onBrowse} className="hidden transition hover:text-teal sm:block">
                Replays
              </button>
              <button onClick={onPlant} className="hidden transition hover:text-teal sm:block">
                Plant a bug
              </button>
              <SoundToggle />
              <ThemeToggle />
            </nav>
          </header>

          <main className="flex flex-1 flex-col justify-center py-14">
            <motion.h1
              initial={{ opacity: 0, y: 24, filter: 'blur(8px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }}
              className="font-display text-[clamp(3.2rem,8.6vw,6rem)] font-bold leading-[0.92] tracking-[-0.035em]"
            >
              Break it.
              <br />
              <span className="text-teal text-glow-teal">Watch it heal.</span>
            </motion.h1>

            <motion.p
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.2, ease: [0.16, 1, 0.3, 1] }}
              className="mt-7 max-w-[34rem] text-base leading-relaxed text-ink/85 sm:text-lg"
            >
              Antibody is an immune system for your deploys. It catches a bug from live traffic,
              has eight agents race to patch it, proves the patch through five gates, and swaps
              it in front of your customers. 57 of 60 seeded bugs healed with no rollback; on a Mac, a median 2.6 seconds from detection.
            </motion.p>

            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.7, delay: 0.32, ease: [0.16, 1, 0.3, 1] }}
              className="mt-9 flex flex-wrap items-center gap-3"
            >
              <button
                data-tour="break"
                onClick={onBreak}
                className="pulse-coral inline-flex items-center gap-3 rounded-2xl bg-coral px-7 py-4 font-display text-xl font-bold text-on-coral transition hover:brightness-110 active:scale-[0.98]"
              >
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M13 2 4.5 13.5H11L10 22l8.5-11.5H12L13 2Z" fill="currentColor" />
                </svg>
                Break My App
              </button>
              <button
                data-tour="plant"
                onClick={onPlant}
                className="inline-flex items-center gap-2.5 rounded-2xl border border-teal/50 bg-ground/40 px-6 py-4 font-display text-lg font-bold text-teal backdrop-blur-sm transition hover:bg-teal/12"
              >
                Plant your own bug
              </button>
              <button data-tour="replays" onClick={onWatchReplay} className="px-2 py-4 text-sm text-mute underline-offset-4 transition hover:text-ink hover:underline">
                or watch a saved heal
              </button>
            </motion.div>

            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: 0.8, delay: 0.6 }}
              className="mt-8 flex flex-wrap items-center gap-x-5 gap-y-2 font-mono text-[13px] tabular-nums text-mute"
            >
              <span className="flex items-center gap-2">
                <span className={`h-2 w-2 rounded-full ${alert ? 'bg-coral pulse-coral' : 'bg-good shadow-[0_0_10px_var(--color-good)]'}`} />
                <span className={alert ? 'text-coral' : 'text-ink'}>{alert ? 'shop is failing' : 'shop is live'}</span>
              </span>
              <span>{live.rps ? live.rps.toFixed(1) : '—'} req/s</span>
              <span className={alert ? 'text-coral' : ''}>{(live.errRate ?? 0).toFixed(2)}% 5xx</span>
            </motion.div>
          </main>

          <div className="flex items-center gap-3 text-xs text-mute">
            <span className="h-8 w-px animate-pulse bg-gradient-to-b from-transparent to-teal/70" />
            Scroll for what happens at 2 AM
          </div>
        </div>
      </section>

      {/* ---------- 2:03 AM ---------- */}
      <TwoAM incident={showcase} />

      {/* ---------- the machine ---------- */}
      <section className="relative px-6 py-28 sm:px-10">
        <div className="mx-auto max-w-6xl">
          <Reveal>
            <h2 className="max-w-3xl font-display text-[clamp(2.2rem,4.6vw,3.6rem)] font-bold leading-[1.04] tracking-tight">
              Five gates between a guess and your customers.
            </h2>
            <p className="mt-5 max-w-2xl text-base leading-relaxed text-ink/80">
              Fast agents guess. Antibody doesn't ship guesses: a patch takes traffic only after it
              proves itself on the requests that failed, on the feature's own tests, and on tests
              the agents have never seen.
            </p>
          </Reveal>

          <Reveal delay={0.1} className="mt-14">
            <ol className="relative grid gap-6 md:grid-cols-5 md:gap-4">
              <svg className="pointer-events-none absolute left-0 right-0 top-[11px] hidden h-2 w-full md:block" preserveAspectRatio="none" viewBox="0 0 100 2" aria-hidden="true">
                <line x1="2" y1="1" x2="98" y2="1" stroke="var(--color-teal)" strokeWidth="0.4" className="flow-line" opacity="0.6" vectorEffect="non-scaling-stroke" />
              </svg>
              {PIPE.map(([title, body], i) => (
                <li key={title} className="relative">
                  <span className={`relative z-10 block h-[22px] w-[22px] rounded-full border-2 ${i === 3 ? 'border-good bg-good/25' : 'border-teal bg-ground'}`} />
                  <div className="mt-4 font-display text-lg font-bold">{title}</div>
                  <p className="mt-1.5 text-[13px] leading-relaxed text-mute">{body}</p>
                </li>
              ))}
            </ol>
          </Reveal>

          <Reveal delay={0.15} className="mt-16 overflow-hidden rounded-3xl border border-line">
            {GATES.map(([g, title, note], i) => (
              <div key={g} className={`grid items-baseline gap-x-6 gap-y-1 px-6 py-5 sm:grid-cols-[5rem_1fr_1.1fr] sm:px-8 ${i % 2 ? 'bg-panel/40' : 'bg-panel/70'}`}>
                <span className="font-mono text-2xl font-bold text-good">{g}</span>
                <span className="font-display text-lg font-bold">{title}</span>
                <span className="text-sm leading-relaxed text-mute">{note}</span>
              </div>
            ))}
          </Reveal>
        </div>
      </section>

      {/* ---------- receipts ---------- */}
      <section className="relative border-t border-line/70 px-6 py-28 sm:px-10">
        <div className="mx-auto max-w-6xl">
          <Reveal>
            <h2 className="max-w-3xl font-display text-[clamp(2.2rem,4.6vw,3.6rem)] font-bold leading-[1.04] tracking-tight">
              Every number here has a receipt.
            </h2>
            <p className="mt-5 max-w-2xl text-base leading-relaxed text-ink/80">
              Thirty seeded incidents per model on the same deploys, run twice: on a Mac, and again on
              a Windows laptop after fixing a verifier bug that had been turning patches away untested.
              Windows starts processes more slowly, so every gate costs more there. Unhealed incidents
              stay in the count. All {stats.total || 67} saved incidents replay offline with matching gate results,
              no API key needed.
            </p>
          </Reveal>
          <Reveal delay={0.1} className="mt-12 overflow-x-auto rounded-3xl border border-line bg-panel/60">
            <table className="w-full min-w-[720px] border-collapse text-left">
              <thead>
                <tr className="border-b border-line text-sm text-mute">
                  <th className="px-6 py-4 font-bold">Model</th>
                  <th className="px-6 py-4 font-bold">Run</th>
                  <th className="px-6 py-4 font-bold">Healed</th>
                  <th className="px-6 py-4 font-bold">First patch</th>
                  <th className="px-6 py-4 font-bold">Verified swap</th>
                  <th className="px-6 py-4 font-bold">Detect → swap</th>
                  <th className="px-6 py-4 font-bold">Failed requests</th>
                </tr>
              </thead>
              <tbody className="font-mono tabular-nums">
                {BENCH.map((b) => (
                  <tr key={b.model + b.run} className="border-b border-line/60 last:border-0">
                    <td className="px-6 py-5">
                      <span className="font-bold text-ink">{b.model}</span>
                      <span className="ml-2 font-sans text-xs text-mute">{b.note}</span>
                    </td>
                    <td className="px-6 py-5 font-sans text-sm text-mute">{b.run}</td>
                    <td className="px-6 py-5 text-2xl font-bold text-good">{b.healed}</td>
                    <td className="px-6 py-5 text-ink/85">{b.first}</td>
                    <td className="px-6 py-5 text-ink/85">{b.swap}</td>
                    <td className="px-6 py-5 text-2xl font-bold text-teal">{b.d2s}</td>
                    <td className="px-6 py-5 text-ink/85">{b.failed}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="border-t border-line/60 px-6 py-3 text-xs text-mute">
              Medians from the start of the break. Source: runs/report/bench.md (Windows), runs/report/bench-macos.md and runs/incidents/.
            </div>
          </Reveal>
          <Reveal delay={0.15} className="mt-6">
            <button onClick={onBrowse} className="text-sm font-bold text-teal underline-offset-4 hover:underline">
              Replay any of the {stats.total || 67} incidents
            </button>
          </Reveal>
        </div>
      </section>

      {/* ---------- close ---------- */}
      <section className="relative overflow-hidden border-t border-line/70 px-6 py-32 sm:px-10">
        <div className="mx-auto flex max-w-6xl flex-col items-start gap-8">
          <Reveal>
            <h2 className="font-display text-[clamp(3rem,8vw,6rem)] font-bold leading-[0.92] tracking-[-0.035em]">
              Go on.
              <br />
              <span className="text-coral text-glow-coral">Break it.</span>
            </h2>
          </Reveal>
          <Reveal delay={0.1} className="flex flex-wrap items-center gap-3">
            <button onClick={onBreak} className="rounded-2xl bg-coral px-7 py-4 font-display text-xl font-bold text-on-coral transition hover:brightness-110 active:scale-[0.98]">
              Break My App
            </button>
            <button onClick={onPlant} className="rounded-2xl border border-teal/50 px-6 py-4 font-display text-lg font-bold text-teal transition hover:bg-teal/10">
              Plant your own bug
            </button>
          </Reveal>
          <Reveal delay={0.2}>
            <code className="rounded-xl border border-line bg-panel2 px-5 py-3 font-mono text-base">
              <span className="text-teal">$</span> python -m antibody up
            </code>
          </Reveal>
        </div>
      </section>
    </div>
  )
}
