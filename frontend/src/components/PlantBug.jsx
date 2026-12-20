import { useEffect, useMemo, useRef, useState } from 'react'
import { motion, AnimatePresence } from 'motion/react'
import CodeRows from './CodeRows.jsx'
import { useSite } from '../lib/site.js'
import { fetchPlantMenu, plantBug } from '../lib/api.js'
import { shortPath, splitLines, tokenizeLine, TOKEN_CLASS } from '../lib/code.js'
import { sfx } from '../lib/sound.js'
import { Wordmark } from './ui.jsx'
import ThemeToggle from './ThemeToggle.jsx'
import BackLink from './BackLink.jsx'

const SUGGEST_OPS = ['flip_compare', 'off_by_one', 'swap_arith', 'sql_clause', 'status_code', 'return_none']

function inRanges(ranges, line) {
  return (ranges || []).some(([a, b]) => line >= a && line <= b)
}

// The part of a mutated line worth reading: from a little before the first changed character.
function changedPart(original, after) {
  const a = after.split('\n')[0]
  const o = original
  let i = 0
  while (i < a.length && i < o.length && a[i] === o[i]) i++
  if (i >= a.length) return a.trim() // the change is on a later line
  const start = Math.max(a.length - a.trimStart().length, i - 18)
  const lead = a.length - a.trimStart().length
  return (start > lead ? '…' : '') + a.slice(start).trim()
}

function Snippet({ text, tone }) {
  return (
    <pre className={`overflow-x-auto rounded-lg px-3 py-2 font-mono text-[12px] leading-5 ${tone === 'bad' ? 'bg-coral/10' : 'bg-ground/80'}`}>
      {splitLines(text).map((ln, i) => (
        <div key={i} className="whitespace-pre">
          {tokenizeLine(ln).map((t, j) => (
            <span key={j} className={TOKEN_CLASS[t.k]}>
              {t.t}
            </span>
          ))}
        </div>
      ))}
    </pre>
  )
}

export default function PlantBug({ onHome, onPlanted, onRandom, initialFeature = null }) {
  const { config } = useSite()
  const features = config?.features || []
  const [picked, setFeature] = useState(initialFeature)
  const feature = picked || features[0]?.feature
  const [menu, setMenu] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [file, setFile] = useState('')
  const [line, setLine] = useState(null)
  const [choice, setChoice] = useState(null) // site id | 'custom'
  const [custom, setCustom] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState(null)
  const scroller = useRef(null)

  // On a hosted Antibody a typed line would run on the server, so it is not offered there.
  const canType = !!config && !config.hosted

  useEffect(() => {
    if (!feature) return
    let cancel = false
    setMenu(null)
    setLoadError(null)
    setLine(null)
    setChoice(null)
    setError(null)
    fetchPlantMenu(feature)
      .then((m) => {
        if (cancel) return
        setMenu(m)
        // Open the file where most of the new feature is.
        const main = Object.keys(m.files).sort((a, b) => (m.feature_lines?.[b]?.length || 0) - (m.feature_lines?.[a]?.length || 0))[0]
        const first = m.feature_lines?.[main]?.[0]
        setFile(main)
        if (first) {
          requestAnimationFrame(() => {
            scroller.current?.scrollTo({ top: Math.max(0, (first[0] - 4) * 21), behavior: 'smooth' })
          })
        }
      })
      .catch((e) => !cancel && setLoadError(String(e.message || e)))
    return () => {
      cancel = true
    }
  }, [feature])

  const lines = useMemo(() => splitLines(menu?.files?.[file] || ''), [menu, file])
  const byLine = useMemo(() => {
    const m = {}
    for (const s of menu?.sites || []) {
      if (s.path !== file) continue
      ;(m[s.line] ||= []).push(s)
    }
    return m
  }, [menu, file])
  const suggestions = useMemo(() => {
    if (!menu) return []
    const out = []
    const seen = new Set()
    const pool = menu.sites.filter(
      (s) => SUGGEST_OPS.includes(s.op) && (!menu.feature_lines?.[s.path]?.length || inRanges(menu.feature_lines?.[s.path], s.line)),
    )
    for (const op of SUGGEST_OPS) {
      const s = pool.find((x) => x.op === op && !seen.has(x.line + x.path))
      if (s) {
        out.push(s)
        seen.add(s.line + s.path)
      }
      if (out.length === 4) break
    }
    return out
  }, [menu])

  const plantable = menu?.plantable || []
  const rows = lines.map((text, i) => {
    const n = i + 1
    const isNew = inRanges(menu?.feature_lines?.[file], n)
    return {
      key: `${file}-${n}`,
      no: n,
      text,
      kind: n === line ? 'pick' : 'plain',
      clickable: plantable.includes(file) && text.trim() !== '',
      newLine: isNew,
      badge: n === line ? 'planting here' : byLine[n] && isNew && n !== line ? `${byLine[n].length} bug${byLine[n].length > 1 ? 's' : ''}` : null,
      badgeTone: 'warn',
    }
  })

  const pick = (path, n, siteId = null) => {
    setFile(path)
    setLine(n)
    setError(null)
    const text = splitLines(menu.files[path])[n - 1] ?? ''
    setCustom(text)
    const opts = menu.sites.filter((s) => s.path === path && s.line === n)
    setChoice(siteId || opts[0]?.id || (canType ? 'custom' : null))
  }

  const options = line ? menu?.sites.filter((s) => s.path === file && s.line === line) || [] : []
  const chosen = options.find((o) => o.id === choice)
  const original = line ? lines[line - 1] ?? '' : ''

  const submit = async () => {
    if (!line || sending) return
    setSending(true)
    setError(null)
    sfx.plant()
    const body =
      choice === 'custom'
        ? { feature, custom: { path: file, line, text: custom } }
        : { feature, site_id: choice }
    try {
      const { status, body: res } = await plantBug(body)
      if (status === 202) {
        onPlanted?.()
        return
      }
      setError(
        status === 409
          ? 'Antibody is busy healing another incident. Try again in a few seconds.'
          : res.error || `Plant failed (HTTP ${status}).`,
      )
    } catch (e) {
      setError(String(e))
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="relative min-h-screen">
      <div className="lab-bg pointer-events-none fixed inset-0" />
      <header className="sticky top-0 z-20 border-b border-line bg-ground/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex shrink-0 items-center gap-2 sm:gap-4">
            <BackLink />
            <button onClick={onHome} className="flex items-center gap-3">
              <Wordmark className="text-base" />
            </button>
          </div>
          <div className="flex items-center gap-1 rounded-xl border border-line bg-panel/70 p-1" role="tablist" aria-label="Feature deploy">
            {features.map(({ feature: f, title: label }) => (
              <button
                key={f}
                role="tab"
                aria-selected={f === feature}
                onClick={() => setFeature(f)}
                className={`rounded-lg px-3 py-1.5 text-xs font-bold transition ${
                  f === feature ? 'bg-teal text-ground' : 'text-mute hover:text-ink'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <button
            onClick={onRandom}
            className="rounded-xl border border-line px-3.5 py-2 text-xs font-bold text-mute transition hover:border-coral/60 hover:text-coral"
          >
            Random bug instead
          </button>
          <ThemeToggle />
        </div>
      </header>

      <main className="relative mx-auto grid max-w-7xl gap-5 px-4 py-6 sm:px-6 lg:grid-cols-12">
        <section className="lg:col-span-8">
          <h1 className="font-display text-3xl font-bold tracking-tight sm:text-4xl">
            Plant your own bug in <span className="text-teal">{menu?.title || FEATURES.find((f) => f[0] === feature)[1]}</span>.
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-mute">
            This is the code the deploy ships. Click any line, pick a bug or write your own, and
            Antibody deploys it in front of live traffic. The agents never see what you changed.
            <span className="text-teal"> Teal line numbers</span> are new in this deploy.
          </p>

          <div className="mt-4 overflow-hidden rounded-xl border border-line bg-code">
            <div className="flex items-center gap-1 border-b border-line bg-panel2/70 px-2 py-1.5" role="tablist" aria-label="Source files">
              {Object.keys(menu?.files || {}).map((f) => (
                <button
                  key={f}
                  role="tab"
                  aria-selected={f === file}
                  onClick={() => setFile(f)}
                  className={`rounded-md px-2.5 py-1 font-mono text-xs transition ${
                    f === file ? 'bg-ground text-ink' : 'text-mute hover:text-ink'
                  } ${plantable.includes(f) ? '' : 'opacity-60'}`}
                >
                  {shortPath(f)}
                </button>
              ))}
              {!plantable.includes(file) && (
                <span className="ml-auto pr-1 text-[11px] text-mute">read-only: schema and seed data</span>
              )}
            </div>
            <div ref={scroller} data-lenis-prevent className="h-[560px] overflow-auto py-2">
              {loadError && <div className="p-6 text-sm text-coral">{loadError}</div>}
              {!menu && !loadError && <div className="p-6 text-sm text-mute">Loading the deploy…</div>}
              {menu && (
                <CodeRows
                  rows={rows}
                  onRowClick={(r) => pick(file, r.no)}
                />
              )}
            </div>
          </div>
        </section>

        <aside className="flex flex-col gap-4 lg:col-span-4 lg:pt-[6.4rem]">
          <AnimatePresence mode="wait">
            {!line ? (
              <motion.div
                key="hint"
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="glass rounded-2xl p-5"
              >
                <div className="font-display text-lg font-bold">Pick a line</div>
                <p className="mt-1 text-sm leading-relaxed text-mute">
                  Or start from one of these. Each is a real mutation of this deploy's code.
                </p>
                <div className="mt-4 flex flex-col gap-2">
                  {suggestions.map((s) => (
                    <button
                      key={s.id}
                      onClick={() => pick(s.path, s.line, s.id)}
                      className="rounded-xl border border-line bg-panel2/60 p-3 text-left transition hover:border-warn/60"
                    >
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-bold text-ink">{s.label}</span>
                        <span className="font-mono text-mute">
                          {shortPath(s.path)}:{s.line}
                        </span>
                      </div>
                      <div className="mt-1.5 truncate font-mono text-[11.5px] text-coral">{changedPart(s.before.split('\n')[0], s.after) || '(line removed)'}</div>
                    </button>
                  ))}
                </div>
              </motion.div>
            ) : (
              <motion.div
                key={`${file}-${line}`}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="glass flex flex-col gap-4 rounded-2xl p-5"
              >
                <div className="flex items-baseline justify-between">
                  <div className="font-display text-lg font-bold">
                    {shortPath(file)}, line {line}
                  </div>
                  <button onClick={() => setLine(null)} className="text-xs text-mute hover:text-ink">
                    clear
                  </button>
                </div>
                <Snippet text={original} />

                <fieldset className="flex min-w-0 flex-col gap-1.5">
                  <legend className="mb-1.5 text-sm font-bold text-ink">Choose the bug</legend>
                  {options.map((o) => (
                    <label
                      key={o.id}
                      className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-2.5 text-sm transition ${
                        choice === o.id ? 'border-warn/70 bg-warn/8' : 'border-line hover:border-line/100 hover:bg-panel2/60'
                      }`}
                    >
                      <input
                        type="radio"
                        name="bug"
                        className="mt-1 accent-warn"
                        checked={choice === o.id}
                        onChange={() => setChoice(o.id)}
                      />
                      <span className="min-w-0">
                        <span className="font-bold text-ink">{o.label}</span>
                        <span className="mt-0.5 block truncate font-mono text-[11.5px] text-coral">{changedPart(original, o.after) || '(line removed)'}</span>
                      </span>
                    </label>
                  ))}
                  {!canType && !options.length && <p className="text-sm text-mute">There is no ready-made bug for this line. Pick a marked line.</p>}
                  {canType && <label
                    className={`flex cursor-pointer items-start gap-2.5 rounded-xl border p-2.5 text-sm transition ${
                      choice === 'custom' ? 'border-warn/70 bg-warn/8' : 'border-line hover:bg-panel2/60'
                    }`}
                  >
                    <input
                      type="radio"
                      name="bug"
                      className="mt-1 accent-warn"
                      checked={choice === 'custom'}
                      onChange={() => setChoice('custom')}
                    />
                    <span className="font-bold text-ink">Write it yourself</span>
                  </label>}
                  {choice === 'custom' && (
                    <textarea
                      value={custom}
                      onChange={(e) => setCustom(e.target.value)}
                      spellCheck={false}
                      rows={3}
                      aria-label={`Replacement for line ${line}`}
                      className="mt-1 w-full resize-y rounded-xl border border-warn/50 bg-ground p-3 font-mono text-[12.5px] leading-5 text-ink caret-warn outline-none focus:border-warn"
                    />
                  )}
                </fieldset>

                {chosen && (
                  <div>
                    <div className="mb-1.5 text-xs text-mute">The deploy will ship</div>
                    <Snippet text={chosen.after} tone="bad" />
                  </div>
                )}

                {error && (
                  <div role="alert" className="rounded-xl border border-coral/50 bg-coral/10 p-3 text-sm leading-relaxed text-ink">
                    {error}
                  </div>
                )}

                <button
                  onClick={submit}
                  disabled={sending || !choice || (choice === 'custom' && custom === original)}
                  className="rounded-2xl bg-coral px-5 py-3.5 font-display text-lg font-bold text-on-coral transition hover:brightness-110 active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {sending ? 'Checking live traffic can see it…' : 'Deploy it and watch it heal'}
                </button>
                <p className="text-xs leading-relaxed text-mute">
                  Antibody only heals bugs customers can see, so it first runs your deploy against
                  live journeys. A bug no journey notices is sent back.
                </p>
              </motion.div>
            )}
          </AnimatePresence>
        </aside>
      </main>
    </div>
  )
}
