import { useRef, useState } from 'react'
import { motion, useMotionValueEvent, useScroll } from 'motion/react'
import { capital, count, useSite } from '../lib/site.js'
import { fmtMs } from './ui.jsx'

// Scroll-pinned comparison. Left: an illustrative night without Antibody (labelled as such).
// Right: the measured timeline of a real saved incident.

const NIGHT = [
  [0, 'The deploy ships. Hidden in it, one wrong line.'],
  [1, 'The first customer hits it.'],
  [28, 'A customer emails support. Nobody is awake.'],
  [295, 'You wake up to a wall of alerts.'],
  [337, 'You roll back. The feature you shipped is gone.'],
  [460, 'Found, fixed, reviewed, redeployed.'],
]
const NIGHT_END = 460

function clock(minutes) {
  const total = 2 * 60 + 3 + Math.floor(minutes)
  const h = Math.floor(total / 60) % 24
  const m = total % 60
  return `${h}:${String(m).padStart(2, '0')}`
}

const ease = (x) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 2)

export default function TwoAM({ incident }) {
  return incident ? <Night incident={incident} /> : null
}

function Night({ incident }) {
  const { config } = useSite()
  const ref = useRef(null)
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end end'] })
  const [p, setP] = useState(0)
  useMotionValueEvent(scrollYProgress, 'change', setP)

  const t = incident.timings
  const base = t.inject ?? 0
  const steps = [
    [0, `${incident?.feature_title || 'The'} deploy ships with the bug.`],
    [t.detect - base, 'Live traffic breaks a business rule. The detector fires.'],
    [t.first_candidate - base, `${capital(count(config?.agents, 'agent'))} race. The first patch lands.`],
    [t.verified - base, 'A patch passes every gate, including tests no agent saw.'],
    [t.swapped - base, 'Traffic hot-swaps to the patched app. The feature stays.'],
  ]
  const endMs = t.swapped - base

  const leftMin = ease(p / 0.92) * NIGHT_END
  const rightMs = ease(p / 0.3) * endMs
  const rightDone = rightMs >= endMs - 1

  return (
    <section ref={ref} data-theme="dark" className="relative h-[320vh] bg-ground text-ink" aria-label="A bad deploy at 2:03 AM, with and without Antibody">
      <div className="sticky top-0 flex h-screen flex-col justify-center overflow-hidden px-6 sm:px-10">
        <div className="mx-auto w-full max-w-6xl">
          <h2 className="max-w-3xl font-display text-[clamp(2.2rem,5vw,4rem)] font-bold leading-[1.02] tracking-tight">
            It's 2:03 AM. Your deploy just shipped a bug.
          </h2>

          <div className="mt-10 grid gap-5 md:grid-cols-2">
            <div className="rounded-3xl border border-line bg-panel/60 p-6 sm:p-8">
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-sm font-bold text-mute">Without Antibody</span>
                <span className="rounded-full border border-line px-2.5 py-0.5 text-[11px] text-mute">illustrative</span>
              </div>
              <div className="mt-3 font-mono text-6xl font-bold tabular-nums text-coral/90 sm:text-7xl">
                {clock(leftMin)}
                <span className="ml-2 text-2xl text-mute">AM</span>
              </div>
              <ol className="mt-6 flex flex-col gap-2.5">
                {NIGHT.map(([m, text]) => (
                  <li
                    key={m}
                    className="flex gap-3 text-sm transition-all duration-500"
                    style={{ opacity: leftMin >= m ? 1 : 0.14, transform: `translateY(${leftMin >= m ? 0 : 6}px)` }}
                  >
                    <span className="w-12 shrink-0 font-mono text-xs tabular-nums text-mute">{clock(m)}</span>
                    <span className={m === 337 ? 'font-bold text-coral' : 'text-ink/85'}>{text}</span>
                  </li>
                ))}
              </ol>
            </div>

            <div className={`rounded-3xl border p-6 transition-colors duration-700 sm:p-8 ${rightDone ? 'border-good/50 bg-good/6' : 'border-teal/40 bg-teal/5'}`}>
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-sm font-bold text-teal">With Antibody</span>
                <span className="rounded-full border border-teal/40 px-2.5 py-0.5 text-[11px] text-teal">measured · saved incident</span>
              </div>
              <div className={`mt-3 font-mono text-6xl font-bold tabular-nums sm:text-7xl ${rightDone ? 'text-good' : 'text-teal'}`}>
                +{(rightMs / 1000).toFixed(2)}
                <span className="ml-2 text-2xl text-mute">s</span>
              </div>
              <ol className="mt-6 flex flex-col gap-2.5">
                {steps.map(([ms, text], i) => (
                  <li
                    key={i}
                    className="flex gap-3 text-sm transition-all duration-500"
                    style={{ opacity: rightMs >= ms - 1 ? 1 : 0.14, transform: `translateY(${rightMs >= ms - 1 ? 0 : 6}px)` }}
                  >
                    <span className="w-12 shrink-0 font-mono text-xs tabular-nums text-mute">{fmtMs(ms)}</span>
                    <span className={i === steps.length - 1 ? 'font-bold text-good' : 'text-ink/85'}>{text}</span>
                  </li>
                ))}
              </ol>
              <motion.p
                animate={{ opacity: rightDone ? 1 : 0, y: rightDone ? 0 : 8 }}
                transition={{ duration: 0.5 }}
                className="mt-6 text-sm leading-relaxed text-ink/80"
              >
                {incident
                  ? incident.failed_requests === 0
                    ? `Not one of ${incident.total_requests} requests returned an error, so an uptime check stayed green while customers got wrong answers. You slept through it; the pull request is waiting in the morning.`
                    : `${incident.failed_requests} of ${incident.total_requests} requests returned a server error before the swap. You slept through it; the pull request is waiting in the morning.`
                  : 'You slept through it; the pull request is waiting in the morning.'}
              </motion.p>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}
