import { useEffect, useMemo, useRef, useState } from 'react'
import { CROWDED, NODE, aroundBugs, bugTrail, buildDiagram, fileName } from '../lib/archmap.js'

const BOX = {
  bug: 'border-2 border-coral bg-panel text-ink',
  affected: 'border border-warn/70 bg-panel text-ink',
  ok: 'border border-line bg-panel text-ink',
}

function Key({ className, children }) {
  return (
    <span className="flex items-center gap-2">
      <span className={`h-3 w-4 shrink-0 rounded ${className}`} />
      {children}
    </span>
  )
}

function Details({ node, map, onBug }) {
  const file = node.kind === 'file' ? map.files.find((f) => f.path === node.id) : null
  const uses = map.edges.filter(([a]) => a === node.id).map(([, b]) => b)
  const usedBy =
    node.kind === 'external'
      ? map.external.find((e) => e.name === node.label).used_by
      : map.edges.filter(([, b]) => b === node.id).map(([a]) => a)
  const broken = (fn) => node.bugs.some((b) => fn.line <= b.line && b.line <= fn.end)
  return (
    <div className="border-t border-line p-5 text-[13px]" aria-live="polite">
      <div className="break-all text-sm font-bold">{node.kind === 'folder' || node.kind === 'external' ? node.label : node.id}</div>
      {node.bugs.map((b) => (
        <button key={`${b.line}${b.title}`} onClick={() => onBug?.(b)} disabled={!onBug} className="mt-2 block text-left text-coral underline-offset-4 enabled:hover:underline">
          Line {b.line}: {b.title}
        </button>
      ))}
      {node.state === 'affected' && <p className="mt-2 text-warn">This uses the broken code, so the bug can show up here too.</p>}
      {node.unreadable && <p className="mt-2 text-coral">This file has a syntax error, so its functions are unknown.</p>}
      <dl className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2">
        {[
          ['Uses', [...uses, ...(file?.uses || [])]],
          ['Used by', usedBy],
        ].map(([title, list]) => (
          <div key={title}>
            <dt className="text-xs text-mute">{title}</dt>
            <dd className="mt-0.5 break-words leading-relaxed">{list.length ? list.join(', ') : 'Nothing'}</dd>
          </div>
        ))}
      </dl>
      {file?.functions.length > 0 && (
        <ul className="mt-4 flex flex-wrap gap-1.5">
          {file.functions.map((fn) => (
            <li
              key={`${fn.line}${fn.name}`}
              className={`rounded-lg border px-2 py-1 font-mono text-[11px] ${broken(fn) ? 'border-coral bg-coral/10 font-bold text-coral' : 'border-line text-mute'}`}
            >
              {fn.name}(){broken(fn) && ' has the bug'}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// bugs: [{ path, line, title }]. testing: the bugs are still being checked.
export default function ArchitectureMap({ map, bugs = [], changed = [], testing = false, onBug }) {
  const wrap = useRef(null)
  const [width, setWidth] = useState(0)
  const [picked, setPicked] = useState(null)
  const [opened, setOpened] = useState([])
  const [whole, setWhole] = useState(false)

  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setWidth(Math.floor(e.contentRect.width)))
    ro.observe(wrap.current)
    return () => ro.disconnect()
  }, [])

  const crowded = map.files.length > CROWDED
  const canFocus = crowded && bugs.some((b) => map.files.some((f) => f.path === b.path))
  const focus = canFocus && !whole
  const d = useMemo(
    () => (width ? buildDiagram(focus ? aroundBugs(map, bugs) : map, bugs, { width, changed, opened }) : null),
    [map, bugs, changed, opened, width, focus],
  )
  const node = d?.nodes.find((n) => n.id === picked) || null
  const affected = d?.nodes.filter((n) => n.state === 'affected').length || 0

  return (
    <section className="glass overflow-hidden rounded-2xl" aria-labelledby="map-title">
      <div className="p-5 pb-0">
        <h2 id="map-title" className="font-display text-xl font-bold">
          How this project fits together
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed text-mute">
          Lines go from a file down to the files it uses. {bugs.length > 0 && testing && 'Marked files may have a bug; the fixes are being tested now. '}
          {bugs.length > 0 && !testing && 'Red marks where a bug is. '}
          {affected > 0 && !testing && 'Amber marks code that depends on it. '}
          {crowded && !focus && 'To keep it readable, a direct line is left out when a longer path shows the same link. '}
          Select a box to see inside.
        </p>
        {canFocus && (
          <div className="mt-4 flex flex-wrap gap-1.5" role="group" aria-label="How much to show">
            {[
              [false, 'Around the bug'],
              [true, `Whole project (${map.files.length} files)`],
            ].map(([value, label]) => (
              <button
                key={label}
                aria-pressed={whole === value}
                onClick={() => {
                  setWhole(value)
                  setPicked(null)
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-bold transition ${whole === value ? 'bg-teal text-ground' : 'bg-panel2 text-mute hover:text-ink'}`}
              >
                {label}
              </button>
            ))}
          </div>
        )}
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs text-mute">
          {bugs.length > 0 && <Key className="border-2 border-coral">{testing ? 'Possible bug' : 'Has the bug'}</Key>}
          {affected > 0 && <Key className="border border-warn/70">May be affected</Key>}
          {changed.length > 0 && <Key className="!h-2 !w-2 rounded-full bg-teal">Changed since the last check</Key>}
          {map.external.length > 0 && <Key className="border border-dashed border-mute/60">Outside package</Key>}
        </div>
      </div>

      <div className="p-5">
        <div ref={wrap} className="relative w-full" style={{ height: d?.height || 120 }}>
          {d && (
            <>
              <svg width={d.width} height={d.height} className="absolute inset-0 overflow-visible" aria-hidden="true" fill="none">
                {[...d.edges]
                  .sort((a, b) => a.spreads - b.spreads)
                  .map((e) => {
                    const on = picked && (e.from === picked || e.to === picked)
                    const stroke = on ? 'stroke-teal' : e.spreads ? 'stroke-warn' : 'stroke-mute'
                    const faint = picked ? (on ? 1 : 0.12) : e.spreads ? 0.95 : e.to.startsWith('external:') ? 0.22 : 0.45
                    return (
                      <path
                        key={`${e.from}>${e.to}`}
                        d={e.d}
                        opacity={faint}
                        strokeWidth={on || e.spreads ? 2.25 : 1.25}
                        strokeDasharray={e.to.startsWith('external:') ? '4 4' : undefined}
                        className={stroke}
                      />
                    )
                  })}
              </svg>
              {d.nodes.map((n) => (
                <button
                  key={n.id}
                  aria-pressed={picked === n.id}
                  title={n.kind === 'file' ? n.id : n.label}
                  onClick={() => setPicked(picked === n.id ? null : n.id)}
                  style={{ left: n.x, top: n.y, width: d.boxWidth, height: NODE.h }}
                  className={`absolute flex flex-col justify-center rounded-xl px-3 text-left transition hover:brightness-105 ${BOX[n.state]} ${
                    n.kind === 'external' ? 'border-dashed !border-mute/60' : ''
                  } ${n.kind === 'folder' ? 'shadow-[3px_3px_0_var(--color-line)]' : ''} ${picked === n.id ? 'ring-2 ring-teal' : ''}`}
                >
                  {n.state === 'bug' && <span className="pointer-events-none absolute inset-0 rounded-[10px] bg-coral/10" />}
                  <span className="relative flex items-center gap-1.5">
                    {n.changed && <span className="h-2 w-2 shrink-0 rounded-full bg-teal" />}
                    <span className="truncate text-[13px] font-bold">{n.label}</span>
                  </span>
                  <span className={`relative mt-0.5 truncate text-[11px] ${n.state === 'bug' ? 'font-bold text-coral' : n.state === 'affected' ? 'text-warn' : 'text-mute'}`}>
                    {n.state === 'bug'
                      ? `${n.bugs.length} ${testing ? 'possible ' : ''}bug${n.bugs.length === 1 ? '' : 's'}`
                      : n.state === 'affected'
                        ? 'may be affected'
                        : n.sub}
                  </span>
                </button>
              ))}
            </>
          )}
        </div>
        {d?.grouped && (
          <div className="mt-4 flex flex-wrap items-center gap-3 text-xs text-mute">
            This is a large project, so files are grouped by folder.
            {node?.kind === 'folder' && (
              <button
                onClick={() => {
                  setOpened([...opened, node.id.slice(7)])
                  setPicked(null)
                }}
                className="font-bold text-teal underline-offset-4 hover:underline"
              >
                Show the files in {node.label}
              </button>
            )}
            {opened.length > 0 && (
              <button onClick={() => setOpened([])} className="font-bold text-teal underline-offset-4 hover:underline">
                Group by folder again
              </button>
            )}
          </div>
        )}
      </div>
      {node && <Details node={node} map={map} onBug={onBug} />}
    </section>
  )
}

function Step({ tone, title, children }) {
  const tones = { coral: 'border-2 border-coral bg-coral/8', warn: 'border border-warn/60', plain: 'border border-line' }
  return (
    <div className={`min-w-0 flex-1 rounded-xl p-3 ${tones[tone]}`}>
      <div className={`text-xs ${{ coral: 'font-bold text-coral', warn: 'text-warn', plain: 'text-mute' }[tone]}`}>{title}</div>
      {children}
    </div>
  )
}

function Names({ list, more }) {
  return (
    <ul className="mt-1.5 flex flex-col gap-1.5">
      {list.map((f) => (
        <li key={`${f.path}${f.name}`} className="min-w-0 text-[12px] leading-snug">
          <span className="break-all font-mono font-bold">{f.name}()</span> <span className="text-mute">{fileName(f.path)}</span>
          {f.route && <span className="block break-all font-mono text-[11px] text-teal">{f.route}</span>}
        </li>
      ))}
      {more > 0 && <li className="text-[11px] text-mute">and {more} more</li>}
    </ul>
  )
}

function Arrow() {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.75" className="shrink-0 rotate-90 self-center text-mute md:rotate-0" aria-hidden="true">
      <path d="M2 10h15m-5-5 5 5-5 5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

// The broken function between the code that calls it and the code it calls.
export function BugTrail({ map, bug }) {
  const t = useMemo(() => (map ? bugTrail(map, bug) : null), [map, bug])
  if (!t) return null
  return (
    <div className="mt-4 flex flex-col gap-2 md:flex-row md:items-stretch">
      {(t.callers.length > 0 || t.broken.route) && (
        <>
          <Step tone="warn" title="Reached from">
            {t.broken.route && <div className="mt-1.5 break-all font-mono text-[12px] font-bold text-teal">{t.broken.route}</div>}
            {t.callers.length > 0 && <Names list={t.callers} more={t.moreCallers} />}
          </Step>
          <Arrow />
        </>
      )}
      <Step tone="coral" title="The bug is here">
        <div className="mt-1.5 break-all font-mono text-[13px] font-bold">{t.broken.name}()</div>
        <div className="text-[11px] text-mute">
          {fileName(bug.path)}, line {bug.line}
        </div>
      </Step>
      {t.calls.length > 0 && (
        <>
          <Arrow />
          <Step tone="plain" title="It then uses">
            <Names list={t.calls} more={t.moreCalls} />
          </Step>
        </>
      )}
    </div>
  )
}
