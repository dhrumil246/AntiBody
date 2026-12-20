import { useEffect, useRef, useState } from 'react'
import { useInView } from 'motion/react'
import { Immune } from './IncidentTheater.jsx'
import SiteHeader, { GitHubMark } from './SiteHeader.jsx'
import { Wordmark } from './ui.jsx'
import { fetchIncident } from '../lib/api.js'
import { capital, clearestFinding, count, diffSides, listOf, useSite } from '../lib/site.js'

const steps = (config) => [
  ['Choose a repo', 'Antibody makes its own copy. Your GitHub repo stays as it is.'],
  [
    `${capital(config?.model || 'AI')} agents read the code`,
    `${capital(count(config?.agents, 'agent'))} or more work at the same time. Each looks for different kinds of mistakes, and writes a fix with a small test.`,
  ],
  ['Meanwhile, your own tests run', 'They show what works before anything changes.'],
  ['Every fix is tried on a separate copy', 'A fix that fails its test, or breaks one of yours, is thrown out.'],
  ['You decide', 'Read the fix and open a pull request with one click, or leave it.'],
]

// A finding from the latest check of the example repo, or a saved repair of the demo shop.
function useSpecimen() {
  const { example, showcase } = useSite()
  const [incident, setIncident] = useState(null)
  const ws = example?.workspace
  const finding = clearestFinding(ws)
  const need = example && !finding ? showcase?.id : null
  useEffect(() => {
    if (need) fetchIncident(need).then(setIncident).catch(() => {})
  }, [need])
  if (finding) {
    return {
      diff: finding.diff,
      title: finding.title,
      why: finding.why,
      proof: `Found by ${count(finding.votes, 'agent')}. ${capital(finding.proof)}.`,
      from: ws.repo,
      view: 'example',
    }
  }
  if (incident?.winner_diff) {
    return {
      diff: incident.winner_diff,
      title: `A bug in the ${incident.summary.feature_title} release`,
      why: `${incident.summary.failed_requests} of ${incident.summary.total_requests} requests failed while it was live.`,
      proof: `${incident.summary.winner}'s patch passed every gate.`,
      from: 'a saved repair of the demo shop',
      view: 'replays',
    }
  }
  return null
}

function Specimen({ onGo }) {
  const [fixed, setFixed] = useState(false)
  const shown = useSpecimen()
  if (!shown) return <div className="min-h-[24rem]" />
  const sides = diffSides(shown.diff)
  return (
    <figure className="min-w-0 overflow-hidden rounded-2xl border border-line bg-panel">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <span className="break-all font-mono text-[13px] text-mute">{sides.path}</span>
        <div role="group" aria-label="Show the code" className="flex rounded-xl border border-line p-1 font-display text-sm">
          {['As pushed', 'With the fix'].map((label, i) => (
            <button
              key={label}
              onClick={() => setFixed(i === 1)}
              aria-pressed={fixed === (i === 1)}
              className={`rounded-lg px-3.5 py-1.5 font-bold transition-colors ${
                fixed !== (i === 1) ? 'text-mute hover:text-ink' : fixed ? 'bg-good text-on-good' : 'bg-coral text-on-coral'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <pre className="max-h-80 overflow-auto border-y border-line bg-code py-4 font-mono text-[13px] leading-7" data-lenis-prevent>
        {(fixed ? sides.after : sides.before).map((l, i) => (
          <div
            key={i}
            className={`flex min-w-max gap-4 px-5 ${
              !l.changed ? 'text-ink/75' : fixed ? 'bg-good/12 font-bold text-good' : 'bg-coral/12 font-bold text-coral'
            }`}
          >
            <span className="select-none text-mute">{l.n}</span>
            <code>{l.text || ' '}</code>
          </div>
        ))}
      </pre>
      <figcaption aria-live="polite" className="px-5 py-5 font-display leading-relaxed">
        <div className={`text-lg font-bold leading-snug ${fixed ? 'text-good' : 'text-coral'}`}>{fixed ? 'Fixed' : shown.title}</div>
        <p className="mt-1.5 text-[15px] text-ink/85">{fixed ? shown.proof : shown.why}</p>
        <p className="mt-3 text-sm text-mute">
          A real result from {shown.from}.{' '}
          <button onClick={() => onGo(shown.view)} className="font-bold text-teal underline-offset-4 hover:underline">
            See all of it
          </button>
        </p>
      </figcaption>
    </figure>
  )
}

function DemoBand({ onDemo, onReplays }) {
  const ref = useRef(null)
  const latest = useSite().benchmarks[0]
  const near = useInView(ref, { once: true, margin: '400px 0px' }) // the 3D scene is large: load it late
  return (
    <section ref={ref} data-theme="dark" aria-labelledby="demo-title" className="relative overflow-hidden bg-ground text-ink">
      {near && <Immune stage="idle" interactive distance={8.2} className="absolute inset-0 opacity-35 md:left-[46%] md:opacity-100" />}
      <div className="pointer-events-none relative mx-auto max-w-6xl px-5 py-28 sm:px-10 md:py-36">
        <div className="pointer-events-auto max-w-lg">
          <h2 id="demo-title" className="font-display text-[clamp(2.4rem,5.5vw,4rem)] font-bold leading-none tracking-tight text-balance">
            Break it. Watch it heal.
          </h2>
          <p className="mt-6 font-display text-lg leading-relaxed text-ink/85">
            Put a bug into a live demo shop and watch the agents repair it while customers keep buying.
            {latest &&
              ` In our last benchmark, ${latest.healed} of ${latest.total} planted bugs were fixed without taking the new feature away.`}
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-3 font-display">
            <button onClick={onDemo} className="rounded-2xl bg-coral px-6 py-3.5 text-lg font-bold text-on-coral transition hover:brightness-110">
              Open the demo shop
            </button>
            <button onClick={onReplays} className="font-bold text-teal underline-offset-4 hover:underline">
              Watch a saved repair
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}

export default function Landing({ account, onGo, onTour, onReplay }) {
  const { config } = useSite()
  const start = () => onGo(account.signedIn ? 'workspaces' : 'signup')
  const startLabel = account.signedIn ? 'Open my workspaces' : 'Sign up with GitHub'
  const main = 'inline-flex items-center gap-3 rounded-2xl bg-teal px-6 py-4 font-display text-lg font-bold text-ground transition hover:brightness-110 active:scale-[0.98]'
  const h2 = 'font-display text-[clamp(2rem,4vw,3rem)] font-bold leading-[1.05] tracking-tight'
  return (
    <div className="relative">
      <SiteHeader account={account} onHome={() => window.scrollTo(0, 0)} onGo={onGo} onTour={onTour}>
        <button onClick={() => onGo('shop')} className="hidden transition hover:text-teal sm:block">
          Demo
        </button>
        <button onClick={() => onGo('example')} className="hidden transition hover:text-teal sm:block">
          Example
        </button>
      </SiteHeader>

      <main>
        <section className="mx-auto grid max-w-6xl items-center gap-12 px-5 pb-24 pt-10 sm:px-10 lg:grid-cols-[1fr_1.05fr] lg:gap-16 lg:pb-32 lg:pt-16">
          <div>
            <h1 className="font-display text-[clamp(2.7rem,6vw,4.4rem)] font-bold leading-[0.98] tracking-[-0.03em] text-balance">
              Push your code. Get fixes that passed a test.
            </h1>
            <p className="mt-7 max-w-[33rem] font-display text-lg leading-relaxed text-ink/85">
              A team of agents{config && ` on ${config.model}, our fast AI model,`} reads your whole project at the same time, then only what changed after each push. Antibody tries every fix on a copy
              of your project, and you choose which ones become pull requests.
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-x-6 gap-y-4">
              <button onClick={start} disabled={!account.ready} className={`${main} disabled:opacity-60`}>
                <GitHubMark />
                {startLabel}
              </button>
              <button onClick={() => onGo('shop')} className="font-display text-lg font-bold text-teal underline-offset-4 hover:underline">
                Try the demo shop
              </button>
            </div>
          </div>
          <Specimen onGo={onGo} />
        </section>

        <section aria-labelledby="how" className="border-t border-line bg-panel">
          <div className="mx-auto grid max-w-6xl gap-12 px-5 py-24 sm:px-10 lg:grid-cols-[1fr_1.6fr]">
            <h2 id="how" className={h2}>
              AI suggests. Tests decide.
            </h2>
            <ol className="relative ml-3 border-l-2 border-teal/30 font-display">
              {steps(config).map(([title, text], i) => (
                <li key={title} className="relative pb-9 pl-9 last:pb-0">
                  <span aria-hidden="true" className="absolute -left-[17px] top-0 flex h-8 w-8 items-center justify-center rounded-full border-2 border-teal bg-panel text-sm font-bold text-teal">
                    {i + 1}
                  </span>
                  <h3 className="text-xl font-bold leading-8">{title}</h3>
                  <p className="mt-1 max-w-[34rem] leading-relaxed text-mute">{text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section aria-labelledby="reads" className="mx-auto max-w-6xl px-5 py-24 sm:px-10">
          <h2 id="reads" className={`${h2} max-w-2xl`}>
            It reads any language, and says what it couldn't test.
          </h2>
          <div className="mt-12 grid gap-x-16 gap-y-12 font-display md:grid-cols-2">
            <div>
              <h3 className="text-xl font-bold text-good">Fixes are tested</h3>
              <dl className="mt-4">
                {(config?.languages.tested || []).map(([name, tools]) => (
                  <div key={name} className="border-t border-line py-4">
                    <dt className="font-bold">{name}</dt>
                    <dd className="mt-0.5 text-mute">with {listOf(tools, 'or')}</dd>
                  </div>
                ))}
              </dl>
            </div>
            <div>
              <h3 className="text-xl font-bold text-warn">Fixes are suggestions to read first</h3>
              <p className="mt-4 border-t border-line pt-4 leading-relaxed">
                {config && `${listOf([...config.languages.read, 'other text files'])}.`}
              </p>
              <p className="mt-3 leading-relaxed text-mute">
                Antibody can't run tests for these yet, so it marks them clearly and never calls them proven.
              </p>
            </div>
          </div>
        </section>

        <DemoBand onDemo={() => onGo('shop')} onReplays={onReplay} />

        <section aria-labelledby="care" className="mx-auto grid max-w-6xl gap-12 px-5 py-24 sm:px-10 lg:grid-cols-[1fr_1.6fr]">
          <h2 id="care" className={h2}>
            What happens to your code
          </h2>
          <dl className="font-display">
            {[
              ['Your repo changes only when you say so', 'Antibody pushes nothing until you press Open pull request, and then only to a new branch.'],
              ['The AI service sees your code', `Code and text files are sent to ${config?.ai_name || 'an AI service'} for review. Files that usually hold secrets, such as .env and private keys, are left out.`],
              account.hosted
                ? ['Your project runs in its own container', 'It has no internet access and can\'t reach other projects. Only you can see your workspaces.']
                : ['Your project runs on this PC', 'Add only projects you trust. You can also turn on Docker to keep them separate.'],
            ].map(([title, text]) => (
              <div key={title} className="border-t border-line py-6 first:border-t-0 first:pt-0">
                <dt className="text-xl font-bold">{title}</dt>
                <dd className="mt-1.5 max-w-[36rem] leading-relaxed text-mute">{text}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="border-t border-line bg-panel">
          <div className="mx-auto flex max-w-6xl flex-col items-start gap-8 px-5 py-20 sm:px-10 md:flex-row md:items-center md:justify-between">
            <h2 className={`${h2} max-w-xl`}>Check your whole project now.</h2>
            <button onClick={start} disabled={!account.ready} className={`${main} disabled:opacity-60`}>
              <GitHubMark />
              {startLabel}
            </button>
          </div>
        </section>
      </main>

      <footer className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-8 font-display text-sm text-mute sm:px-10">
        <Wordmark className="text-base text-ink" />
        {config?.source_url && <a href={config.source_url} target="_blank" rel="noreferrer" className="transition hover:text-teal">
          Source code on GitHub
        </a>}
      </footer>
    </div>
  )
}
