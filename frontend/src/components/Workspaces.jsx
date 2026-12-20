import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  addWorkspace, checkWorkspace, fetchHistory, fetchPastCheck, fetchRepos, fetchWorkspace, fetchWorkspaces, openPull,
  removeWorkspace, signOut,
} from '../lib/api.js'
import { STEPS, checkSummary, pullBlocked, timeAgo } from '../lib/workspaces.js'
import { DiffBlock, Pill, Wordmark } from './ui.jsx'
import ThemeToggle from './ThemeToggle.jsx'
import BackLink from './BackLink.jsx'
import { capital, count, useSite } from '../lib/site.js'
import ArchitectureMap, { BugTrail } from './ArchitectureMap.jsx'

const NONE = []
const bugId = (f) => `bug-${f.path}-${f.line}`.replace(/[^\w-]/g, '-')

const quietButton =
  'rounded-xl border border-line px-3.5 py-2 text-xs font-bold text-mute transition hover:border-teal/50 hover:text-teal disabled:opacity-50'
const mainButton =
  'rounded-2xl bg-teal px-6 py-3.5 font-display text-lg font-bold text-ground transition hover:brightness-110 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50'

function Notice({ tone = 'warn', children }) {
  const tones = { warn: 'border-warn/40 bg-warn/8 text-warn', coral: 'border-coral/40 bg-coral/8 text-coral' }
  return (
    <div role="status" className={`break-words rounded-xl border px-4 py-3 text-[13px] leading-relaxed ${tones[tone]}`}>
      {children}
    </div>
  )
}

function AddProject({ existing, isolated, onAdded, onCancel }) {
  const { config } = useSite()
  const [repos, setRepos] = useState(null)
  const [query, setQuery] = useState('')
  const [picked, setPicked] = useState('')
  const [trusted, setTrusted] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    fetchRepos()
      .then(setRepos)
      .catch((e) => {
        setRepos([])
        setError(e.message)
      })
  }, [])

  const q = query.trim()
  const shown = useMemo(
    () => (repos || []).filter((r) => r.repo.toLowerCase().includes(q.toLowerCase())),
    [repos, q],
  )
  const typed = /^(https:\/\/github\.com\/)?[\w-]+\/[\w.-]+\/?$/.test(q) && !shown.length ? q : ''
  const choice = picked || typed

  const add = async () => {
    setSaving(true)
    setError('')
    try {
      onAdded(await addWorkspace(choice, trusted))
    } catch (e) {
      setError(e.message)
      setSaving(false)
    }
  }

  return (
    <div className="glass rounded-2xl p-5 sm:p-6">
      <h1 className="font-display text-2xl font-bold">Add a project</h1>
      <p className="mt-1.5 text-sm leading-relaxed text-mute">
        Pick a repo from your GitHub account. Antibody reads every kind of code, and can test its fixes in Python,
        JavaScript and TypeScript.
      </p>
      <input
        value={query}
        onChange={(e) => {
          setQuery(e.target.value)
          setPicked('')
        }}
        placeholder="Search your repos, or type owner/name"
        aria-label="Search your repos"
        className="mt-4 w-full rounded-xl border border-line bg-ground px-4 py-3 text-sm outline-none transition placeholder:text-mute focus:border-teal"
      />
      <div className="mt-3 flex max-h-80 flex-col gap-1.5 overflow-y-auto pr-1" data-lenis-prevent>
        {!repos && <div className="p-4 text-sm text-mute">Loading your repos…</div>}
        {shown.map((r) => {
          const added = existing.includes(r.repo)
          return (
            <button
              key={r.repo}
              disabled={added}
              aria-pressed={picked === r.repo}
              onClick={() => setPicked(r.repo)}
              className={`rounded-xl border px-4 py-3 text-left transition disabled:opacity-50 ${
                picked === r.repo ? 'border-teal bg-teal/8' : 'border-line bg-panel/70 hover:bg-panel2'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="break-all text-sm font-bold">{r.repo}</span>
                <span className="text-[11px] text-mute">
                  {[added && 'added', r.language, r.private && 'private'].filter(Boolean).join(' · ')}
                </span>
              </div>
              {r.description && <div className="mt-1 line-clamp-1 text-xs text-mute">{r.description}</div>}
            </button>
          )
        })}
        {repos && !shown.length && (
          <div className="p-4 text-sm text-mute">{typed ? `Add ${typed}` : 'No repo matches. Type it as owner/name.'}</div>
        )}
      </div>

      <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-panel2/60 p-4 text-[13px] leading-relaxed">
        <input type="checkbox" checked={trusted} onChange={(e) => setTrusted(e.target.checked)} className="mt-1 accent-teal" />
        <span>
          {isolated ? 'I may use this project here.' : 'I trust this project.'} Antibody will install and run its code{' '}
          {isolated ? 'in a separate container without internet access' : 'on this PC'}, and send its code and text files to the
          {config?.ai_name || 'AI'} service for review.
        </span>
      </label>
      {error && (
        <div className="mt-3">
          <Notice tone="coral">{error}</Notice>
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button onClick={add} disabled={!choice || !trusted || saving} className={mainButton}>
          {saving ? 'Adding…' : 'Create workspace'}
        </button>
        {onCancel && (
          <button onClick={onCancel} className={quietButton}>
            Cancel
          </button>
        )}
      </div>
    </div>
  )
}

function Progress({ job }) {
  const { config } = useSite()
  return (
    <ol className="glass mt-5 flex flex-col gap-3 rounded-2xl p-5" aria-live="polite">
      {STEPS.map(([key, label]) => {
        const step = job.steps[key]
        const now = step && !step.done
        return (
          <li key={key} className={`flex items-center gap-3 text-sm ${now ? 'text-ink' : step ? 'text-mute' : 'text-mute/60'}`}>
            <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${now ? 'animate-pulse bg-teal' : step ? 'bg-good' : 'bg-line'}`} />
            <span className={now ? 'font-bold' : ''}>
              {key === 'agents' && config ? label.replace('Agents', `Agents on ${config.model}`) : label}
            </span>
            {now && step.detail && <span className="text-xs text-mute">{step.detail}</span>}
          </li>
        )
      })}
    </ol>
  )
}

function PullRequest({ ws, f, onPull }) {
  const [step, setStep] = useState('') // '' | 'ask' | 'sending'
  const [error, setError] = useState('')
  if (f.pr) {
    return (
      <a href={f.pr.url} target="_blank" rel="noreferrer" className={quietButton}>
        View pull request {f.pr.number}
      </a>
    )
  }
  const blocked = pullBlocked(ws, f)
  if (blocked) return <span className="text-xs text-mute">{blocked}</span>
  const send = async () => {
    setStep('sending')
    setError('')
    try {
      await onPull(f.id)
    } catch (e) {
      setError(e.message)
    }
    setStep('')
  }
  return (
    <>
      {step === 'ask' ? (
        <>
          <span className="text-xs text-mute">
            This adds a branch and a pull request to {ws.repo}, under your name. {ws.branch} stays as it is.
          </span>
          <button onClick={send} className="rounded-xl bg-teal px-3.5 py-2 text-xs font-bold text-ground">
            Open it
          </button>
          <button onClick={() => setStep('')} className={quietButton}>
            Cancel
          </button>
        </>
      ) : (
        <button onClick={() => setStep('ask')} disabled={step === 'sending'} className={quietButton}>
          {step === 'sending' ? 'Opening…' : 'Open pull request'}
        </button>
      )}
      {error && (
        <div className="w-full">
          <Notice tone="coral">{error}</Notice>
        </div>
      )}
    </>
  )
}

function History({ ws, shown, onShow }) {
  const [checks, setChecks] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    fetchHistory(ws.id).then(setChecks).catch((e) => setError(e.message))
  }, [ws.id, ws.result])
  if (error) return <div className="mt-5"><Notice tone="coral">{error}</Notice></div>
  if (!checks?.length) return null
  const open = async (c) => {
    setError('')
    try {
      onShow(c.id === ws.result?.id ? null : await fetchPastCheck(ws.id, c.id))
    } catch (e) {
      setError(e.message)
    }
  }
  return (
    <details className="glass mt-5 rounded-2xl p-5" open={!!shown}>
      <summary className="cursor-pointer text-sm font-bold">Past checks ({checks.length})</summary>
      <ol className="mt-3 flex max-h-72 flex-col gap-1.5 overflow-y-auto pr-1" data-lenis-prevent>
        {checks.map((c) => {
          const active = c.id === (shown?.id || ws.result?.id)
          const prs = c.findings.filter((f) => f.pr).length
          return (
            <li key={c.id}>
              <button
                onClick={() => open(c)}
                aria-current={active || undefined}
                className={`w-full rounded-xl border px-4 py-3 text-left transition ${
                  active ? 'border-teal/60 bg-teal/8' : 'border-line bg-panel/70 hover:bg-panel2'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                  <span className="font-bold">{checkSummary(c).title}</span>
                  <span className="text-xs text-mute">{timeAgo(c.checked_at)}</span>
                </div>
                <div className="mt-1 break-words text-xs text-mute">
                  <span className="font-mono text-teal">{c.head.slice(0, 7)}</span> {c.commits[0]?.subject}
                  {prs > 0 && ` · ${prs} pull request${prs === 1 ? '' : 's'} opened`}
                </div>
              </button>
            </li>
          )
        })}
      </ol>
    </details>
  )
}

function Finding({ f, map, ws, onPull, open, onOpen }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(f.diff)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      // clipboard blocked: the fix can still be selected by hand
    }
  }
  return (
    <details id={bugId(f)} open={open} onToggle={(e) => onOpen(e.currentTarget.open)} className="group scroll-mt-20 border-t border-line first:border-t-0">
      <summary className="flex cursor-pointer list-none items-start gap-3 px-5 py-4 transition hover:bg-panel2/60 [&::-webkit-details-marker]:hidden">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="mt-1 shrink-0 text-mute transition-transform group-open:rotate-90">
          <path d="m9 5 7 7-7 7" />
        </svg>
        <span className="min-w-0 flex-1">
          <span className="block font-display text-[15px] font-bold leading-snug">{f.title}</span>
          <span className="mt-0.5 block break-all font-mono text-xs text-mute">
            {f.path}:{f.line}
          </span>
        </span>
        <Pill tone={{ proven: 'good', tested: 'teal' }[f.status] || 'warn'} className="shrink-0">
          {{ proven: 'fix proven', tested: 'fix tested' }[f.status] || 'suggestion'}
        </Pill>
      </summary>
      <div className="px-5 pb-5 sm:pl-12">
      <p className="text-xs text-mute">
        {capital(f.severity)} severity, found by {count(f.votes, 'agent')}{f.earlier && ' in an earlier check'}
      </p>
      {f.why && <p className="mt-2.5 text-sm leading-relaxed text-ink/85">{f.why}</p>}
      <BugTrail map={map} bug={f} />
      <div className="mt-4 rounded-xl border border-line bg-code p-3">
        <DiffBlock diff={f.diff} maxLines={60} />
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <span className="text-xs text-mute">{f.proof}</span>
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={copy} className={quietButton}>
            {copied ? 'Copied' : 'Copy fix'}
          </button>
          {onPull ? (
            <PullRequest ws={ws} f={f} onPull={onPull} />
          ) : (
            f.pr && <PullRequest ws={ws} f={f} />
          )}
        </div>
      </div>
      {f.test && (
        <details className="mt-3 text-xs text-mute">
          <summary className="cursor-pointer transition hover:text-ink">See the test for this bug</summary>
          <pre className="mt-2 overflow-x-auto rounded-xl border border-line bg-code p-3 text-ink/85">{f.test}</pre>
        </details>
      )}
      </div>
    </details>
  )
}

// What to know about a check, apart from the bugs. The first ones change how to read the result.
function notesOf(r) {
  const main = []
  const more = []
  if (r.partial) {
    main.push(
      `This check read only what the last ${r.last_commits === 1 ? 'commit' : `${r.last_commits} commits`} changed. Older code has not been checked yet.`,
    )
  }
  if (r.untested) {
    main.push(
      `${r.agents ? 'The agents read your code, but nothing could be tested' : 'Nothing could be tested'}: ${r.untested}. The next check starts over and tests everything.`,
    )
  }
  if (r.setup_problem) more.push(`Some packages could not be installed, so tests may not run properly: ${r.setup_problem}`)
  if (r.tests?.not_run?.length) more.push(`Some of the project's tests could not run: ${r.tests.not_run.join(', ')}.`)
  if (r.agents?.failed) more.push(`${r.agents.failed} of ${r.agents.asked} agents could not answer. ${r.agents.error}`)
  if (r.skipped.length) {
    more.push(
      `Not read, because ${r.skipped.length === 1 ? 'it is' : 'they are'} too large for one check: ${r.skipped.slice(0, 8).join(', ')}${r.skipped.length > 8 ? ' and more' : ''}.`,
    )
  }
  return { main, more }
}

function Details({ r, notes }) {
  const heading = 'font-display text-sm font-bold'
  return (
    <div className="glass flex flex-col gap-6 rounded-2xl p-5">
      {notes.length > 0 && (
        <section>
          <h3 className={heading}>Good to know</h3>
          <ul className="mt-2 flex flex-col gap-2 text-[13px] leading-relaxed text-mute">
            {notes.map((n) => (
              <li key={n} className="break-words">{n}</li>
            ))}
          </ul>
        </section>
      )}
      {r.thrown_out?.length > 0 && (
        <section>
          <h3 className={heading}>Ideas thrown out ({r.thrown_out.length})</h3>
          <p className="mt-1 text-xs text-mute">An agent thought these were bugs, but the fix did not hold up.</p>
          <ul className="mt-2 flex max-h-72 flex-col gap-2 overflow-y-auto text-[13px]" data-lenis-prevent>
            {r.thrown_out.map((t, i) => (
              <li key={i} className="break-words">
                <span className="text-ink">{t.title}</span>
                <span className="block font-mono text-xs text-mute">
                  {t.path}:{t.line}, {t.reason}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {r.commits.length > 0 && (
        <section>
          <h3 className={heading}>{r.last_commits ? 'Commits checked' : r.base ? 'New commits' : 'Latest commits'}</h3>
          <ul className="mt-2 flex max-h-60 flex-col gap-1.5 overflow-y-auto text-[13px] text-mute" data-lenis-prevent>
            {r.commits.map((c) => (
              <li key={c.sha} className="break-words">
                <span className="font-mono text-teal">{c.sha}</span> <span className="text-ink">{c.subject}</span> by {c.author}
              </li>
            ))}
          </ul>
        </section>
      )}
      {r.tests?.output && (
        <section>
          <h3 className={heading}>What the project's tests printed</h3>
          <pre className="mt-2 max-h-80 overflow-auto rounded-xl border border-line bg-code p-3 text-xs text-ink/85" data-lenis-prevent>
            {r.tests.output}
          </pre>
        </section>
      )}
    </div>
  )
}

// Without onPull it is only for looking at.
export function Result({ r, ws, onPull }) {
  const sum = checkSummary(r)
  const notes = notesOf(r)
  const tabs = [
    r.findings.length > 0 && ['bugs', `Bugs (${r.findings.length})`],
    r.map?.files.length > 0 && ['map', 'Project map'],
    (notes.more.length > 0 || r.commits.length > 0 || r.tests?.output || r.thrown_out?.length) && ['details', 'Details'],
  ].filter(Boolean)
  const [tab, setTab] = useState('')
  const [open, setOpen] = useState('')
  const shown = tabs.some(([id]) => id === tab) ? tab : tabs[0]?.[0]
  const showBug = (b) => {
    setTab('bugs')
    setOpen(bugId(b))
    requestAnimationFrame(() => document.getElementById(bugId(b))?.scrollIntoView({ behavior: 'smooth' }))
  }
  return (
    <div className="mt-5 flex flex-col gap-4">
      <div className="glass rounded-2xl p-5">
        <h2 className={`font-display text-2xl font-bold ${{ good: 'text-good', warn: 'text-warn', coral: 'text-coral' }[sum.tone]}`}>
          {sum.title}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-mute">
          {r.message ? `${r.message} ` : ''}
          {r.agents && `${r.files.length.toLocaleString('en')} file${r.files.length === 1 ? '' : 's'} read. `}
          Project's own tests: {sum.tests.charAt(0).toLowerCase() + sum.tests.slice(1)}.
          {r.rejected > 0 && ` ${r.rejected} other idea${r.rejected === 1 ? '' : 's'} thrown out because the fix did not hold up.`}
        </p>
        {notes.main.map((n) => (
          <p key={n} className="mt-3 break-words border-l-2 border-warn pl-3 text-[13px] leading-relaxed text-warn">
            {n}
          </p>
        ))}
      </div>
      {tabs.length > 1 && (
        <div className="flex gap-1 self-start rounded-xl border border-line bg-panel/70 p-1" role="group" aria-label="What to show">
          {tabs.map(([id, label]) => (
            <button
              key={id}
              aria-pressed={shown === id}
              onClick={() => setTab(id)}
              className={`rounded-lg px-3.5 py-1.5 font-display text-sm font-bold transition ${shown === id ? 'bg-teal text-ground' : 'text-mute hover:text-ink'}`}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {shown === 'bugs' && (
        <div className="glass overflow-hidden rounded-2xl">
          {r.findings.map((f) => (
            <Finding
              key={f.id || `${f.path}:${f.line}:${f.title}`}
              f={f}
              map={r.map}
              ws={ws}
              onPull={onPull}
              open={open === bugId(f)}
              onOpen={(on) => setOpen((now) => (on ? bugId(f) : now === bugId(f) ? '' : now))}
            />
          ))}
        </div>
      )}
      {shown === 'map' && <ArchitectureMap map={r.map} bugs={r.findings} changed={r.base ? r.files : NONE} onBug={showBug} />}
      {shown === 'details' && <Details r={r} notes={notes.more} />}
    </div>
  )
}

// What to check: new work, everything, or only the last few commits.
function CheckBar({ ws, busy, onCheck }) {
  const { config } = useSite()
  const [picked, setPicked] = useState('')
  const [typed, setTyped] = useState(null)
  const choices = [
    ws.last_checked && ['new', 'New work', 'Reads every commit since the last full check.'],
    ['whole', 'Entire repo', 'Reads all the code, newest files first. This takes the longest.'],
    config && ['last', 'Last commits', 'Reads only what the last few commits changed. This is the quickest.'],
  ].filter(Boolean)
  const what = choices.find(([id]) => id === picked) || choices[0]
  const value = typed ?? String(config?.recent_commits ?? '')
  const n = Number(value)
  const good = what[0] !== 'last' || (Number.isInteger(n) && n >= 1 && n <= config.max_commits)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        if (good) onCheck({ new: {}, whole: { whole: true }, last: { commits: n } }[what[0]])
      }}
      className="glass mt-5 flex flex-wrap items-center justify-between gap-4 rounded-2xl p-4"
    >
      <fieldset disabled={busy} className="min-w-0">
        <legend className="sr-only">What to check</legend>
        <div className="flex flex-wrap items-center gap-1.5">
          {choices.map(([id, label]) => (
            <label
              key={id}
              className={`cursor-pointer rounded-lg px-3.5 py-2 font-display text-sm font-bold transition has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-teal ${
                what[0] === id ? 'bg-teal/12 text-teal' : 'text-mute hover:text-ink'
              }`}
            >
              <input type="radio" name="what" checked={what[0] === id} onChange={() => setPicked(id)} className="sr-only" />
              {label}
            </label>
          ))}
          {what[0] === 'last' && (
            <input
              type="number"
              min="1"
              max={config.max_commits}
              value={value}
              onChange={(e) => setTyped(e.target.value)}
              aria-label="How many commits"
              className="w-16 rounded-lg border border-line bg-panel px-2 py-1.5 text-center text-sm text-ink outline-none focus:border-teal"
            />
          )}
        </div>
        <p className="mt-1.5 px-1 text-xs text-mute">{good ? what[2] : `Type a number from 1 to ${config.max_commits}.`}</p>
      </fieldset>
      <button data-tour="check" type="submit" disabled={busy || !good} className={mainButton}>
        {busy ? 'Checking…' : 'Check'}
      </button>
    </form>
  )
}

function Project({ ws, hasKey, onCheck, onRemove, onPull }) {
  const [past, setPast] = useState(null)
  const [confirm, setConfirm] = useState(false)
  const busy = !!ws.job
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="break-all font-display text-2xl font-bold sm:text-3xl">{ws.repo}</h1>
          <p className="mt-1.5 text-sm text-mute">
            {ws.example && 'An example to try · '}
            {ws.branch} branch · {ws.result ? `last checked ${timeAgo(ws.result.checked_at)}${ws.result.seconds ? `, in ${Math.ceil(ws.result.seconds)} seconds` : ''}` : 'not checked yet'}
          </p>
        </div>
      </div>
      <CheckBar ws={ws} busy={busy} onCheck={(options) => { setPast(null); onCheck(options) }} />
      {!hasKey && (
        <div className="mt-5">
          <Notice>
            No FIREWORKS_API_KEY is set, so the agents can't review code yet. A check will only run the project's own
            tests. Add the key to .env and restart Antibody.
          </Notice>
        </div>
      )}
      {ws.error && !busy && (
        <div className="mt-5">
          <Notice tone="coral">The last check stopped: {ws.error}</Notice>
        </div>
      )}
      {busy && <Progress job={ws.job} />}
      {busy && ws.job.map?.files.length > 0 && (
        <div className="mt-5">
          <ArchitectureMap map={ws.job.map} bugs={ws.job.suspects || NONE} changed={ws.job.new_only ? ws.job.reviewing : NONE} testing />
        </div>
      )}
      {!busy && past && (
        <div className="mt-5 flex flex-wrap items-center gap-3 text-sm">
          <span>You are looking at a check from {timeAgo(past.checked_at)}.</span>
          <button onClick={() => setPast(null)} className={quietButton}>
            Back to the latest
          </button>
        </div>
      )}
      {!busy && past && <Result key={past.id} r={past} ws={ws} />}
      {!busy && !past && ws.result && <Result key={ws.result.id || ws.result.checked_at} r={ws.result} ws={ws} onPull={onPull} />}
      {!busy && !ws.result && !ws.error && (
        <div className="glass mt-5 rounded-2xl p-6 text-sm leading-relaxed text-mute">
          The first check reviews the whole project, newest files first. After that, each check only looks at commits
          added since the last one, unless you choose otherwise above. Antibody works on its own copy and only sends something to GitHub when you open a pull request.
        </div>
      )}
      {!busy && <History ws={ws} shown={past} onShow={setPast} />}
      {!busy && (
        <div className="mt-6 flex flex-wrap items-center gap-3">
          {ws.last_checked && (
            <button onClick={() => { setPast(null); onCheck({ again: true }) }} className={quietButton}>
              Check the same commits again
            </button>
          )}
          {confirm ? (
            <>
              <span className="text-xs text-mute">Delete Antibody's copy? Your GitHub repo is not touched.</span>
              <button onClick={onRemove} className="rounded-xl bg-coral px-3.5 py-2 text-xs font-bold text-on-coral">
                Delete
              </button>
              <button onClick={() => setConfirm(false)} className={quietButton}>
                Keep
              </button>
            </>
          ) : ws.example ? null : (
            <button onClick={() => setConfirm(true)} className={quietButton}>
              Remove workspace
            </button>
          )}
        </div>
      )}
    </>
  )
}

export default function Workspaces({ onHome, onSignIn }) {
  const signIn = useRef(onSignIn)
  signIn.current = onSignIn
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null)
  const [adding, setAdding] = useState(false)

  const load = useCallback(() => {
    setError('')
    fetchWorkspaces()
      .then((d) => {
        setData(d)
        setSelected((s) => s || d.workspaces[0]?.id || null)
      })
      .catch((e) => (e.status === 401 ? signIn.current() : setError(e.message)))
  }, [])
  useEffect(load, [load])

  const put = useCallback((ws) => {
    setData((d) => ({
      ...d,
      workspaces: d.workspaces.some((w) => w.id === ws.id)
        ? d.workspaces.map((w) => (w.id === ws.id ? ws : w))
        : [ws, ...d.workspaces],
    }))
  }, [])

  // Follow every running check, also one started before this page was opened.
  const running = (data?.workspaces || []).filter((w) => w.job).map((w) => w.id).join(',')
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => {
      for (const id of running.split(',')) 
        fetchWorkspace(id)
          .then(put)
          .catch((e) => e.status === 401 && signIn.current())
    }, 1000)
    return () => clearInterval(t)
  }, [running, put])

  const ws = data?.workspaces.find((w) => w.id === selected)
  const showAdd = data && (adding || !data.workspaces.length)

  const act = async (fn) => {
    setError('')
    try {
      await fn()
    } catch (e) {
      if (e.status === 401) signIn.current()
      else setError(e.message)
    }
  }

  return (
    <div className="relative min-h-screen">
      <div className="lab-bg pointer-events-none fixed inset-0" />
      <header className="sticky top-0 z-20 border-b border-line bg-ground/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex shrink-0 items-center gap-2 sm:gap-4">
            <BackLink />
            <button onClick={onHome} aria-label="Antibody home">
              <Wordmark className="text-base" />
            </button>
          </div>
          <div className="flex min-w-0 items-center gap-3">
            {data && <span className="truncate text-xs text-mute">{data.login} on GitHub</span>}
            {data?.hosted && (
              <button
                onClick={() =>
                  act(async () => {
                    await signOut()
                    onHome()
                  })
                }
                className={quietButton}
              >
                Sign out
              </button>
            )}
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className="relative mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-6 lg:grid-cols-12">
        <aside data-tour="spaces" className="flex flex-col gap-2 lg:col-span-3">
          <h2 className="px-1 text-sm font-bold">Your workspaces</h2>
          {data?.workspaces.map((w) => (
            <button
              key={w.id}
              onClick={() => {
                setSelected(w.id)
                setAdding(false)
              }}
              className={`rounded-xl border p-3 text-left transition ${
                !showAdd && w.id === selected ? 'border-teal/60 bg-teal/8' : 'border-line bg-panel/70 hover:bg-panel2'
              }`}
            >
              <div className="break-all text-sm font-bold">{w.repo}</div>
              {w.example && <Pill tone="teal" className="mt-1.5">example</Pill>}
              <div className="mt-1 text-xs text-mute">
                {w.job ? 'Checking…' : w.error ? 'Last check stopped' : w.result ? checkSummary(w.result).title : 'Not checked yet'}
              </div>
            </button>
          ))}
          {data && !showAdd && (
            <button data-tour="add-project" onClick={() => setAdding(true)} className="rounded-xl border border-dashed border-teal/50 p-3 text-sm font-bold text-teal transition hover:bg-teal/8">
              Add a project
            </button>
          )}
        </aside>

        <section className="min-w-0 lg:col-span-9">
          {error && (
            <div className="mb-4 flex flex-col items-start gap-3">
              <Notice tone="coral">{error}</Notice>
              {!data && (
                <button onClick={load} className={quietButton}>
                  Try again
                </button>
              )}
            </div>
          )}
          {!data && !error && <div className="glass rounded-2xl p-10 text-center text-sm text-mute">Connecting to GitHub…</div>}
          {showAdd && (
            <AddProject
              existing={data.workspaces.map((w) => w.repo)}
              isolated={data.isolated}
              onCancel={data.workspaces.length ? () => setAdding(false) : null}
              onAdded={(w) => {
                put(w)
                setSelected(w.id)
                setAdding(false)
              }}
            />
          )}
          {!showAdd && ws && (
            <Project
              key={ws.id}
              ws={ws}
              hasKey={data.has_model_key}
              onPull={async (finding) => put(await openPull(ws.id, finding))}
              onCheck={(options) => act(async () => put(await checkWorkspace(ws.id, options)))}
              onRemove={() =>
                act(async () => {
                  await removeWorkspace(ws.id)
                  const rest = data.workspaces.filter((w) => w.id !== ws.id)
                  setData({ ...data, workspaces: rest })
                  setSelected(rest[0]?.id || null)
                })
              }
            />
          )}
        </section>
      </main>
    </div>
  )
}
