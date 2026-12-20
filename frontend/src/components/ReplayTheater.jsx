import { useEffect, useMemo, useRef, useState } from 'react'
import { applyEventsUpTo, buildReplayTimeline } from '../lib/replay.js'
import IncidentTheater from './IncidentTheater.jsx'
import { fmtMs } from './ui.jsx'

const SPEEDS = [0.25, 0.5, 1, 2]

export default function ReplayTheater({
  evidence,
  autoPlay = true,
  defaultSpeed = 0.6,
  loop = false,
  caption,
  compact = false,
  wide = true,
  onEnd,
}) {
  const onEndRef = useRef(onEnd)
  onEndRef.current = onEnd
  const timeline = useMemo(() => buildReplayTimeline(evidence), [evidence])
  const [playhead, setPlayhead] = useState(0)
  const [playing, setPlaying] = useState(autoPlay)
  const [speed, setSpeed] = useState(defaultSpeed)
  const speedRef = useRef(speed)
  speedRef.current = speed
  const playheadRef = useRef(playhead)
  playheadRef.current = playhead
  const dur = timeline.durationMs

  // restart when evidence changes
  useEffect(() => {
    setPlayhead(0)
    playheadRef.current = 0
    setPlaying(autoPlay)
    setSpeed(defaultSpeed)
  }, [evidence, autoPlay, defaultSpeed])

  useEffect(() => {
    if (!playing) return
    let raf
    let last = performance.now()
    const tick = (now) => {
      const dt = Math.min(now - last, 80)
      last = now
      let next = playheadRef.current + dt * speedRef.current
      if (next >= dur) {
        if (loop) {
          next = 0
        } else {
          next = dur
          setPlayhead(dur)
          playheadRef.current = dur
          setPlaying(false)
          onEndRef.current?.()
          return
        }
      }
      playheadRef.current = next
      setPlayhead(next)
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing, dur, loop])

  const state = useMemo(() => applyEventsUpTo(timeline.events, playhead), [timeline, playhead])
  const meta = {
    isReplay: true,
    feature_title: evidence.summary?.feature_title || timeline.title,
    operator: evidence.deploy?.mutant?.operator,
    file: evidence.deploy?.mutant
      ? `${evidence.deploy.mutant.path}:${evidence.deploy.mutant.line}`
      : '',
    models: evidence.models || [],
    winner_diff: evidence.winner_diff || '',
    winner: evidence.winner,
    incidentId: evidence.incident?.id,
    pr: evidence.pr ? { status: 'opened', ...evidence.pr } : null,
    memory: evidence.memory?.length
      ? { count: evidence.memory.length, recalled: evidence.memory }
      : null,
  }
  const cap = caption ? caption(state, playhead, timeline) : null
  const pct = Math.min(100, (playhead / dur) * 100)

  return (
    <div className="flex flex-col gap-4">
      {cap && (
        <div className="glass flex items-center gap-3 rounded-2xl border-teal/30 px-4 py-3">
          <span className="h-2 w-2 shrink-0 rounded-full bg-teal shadow-[0_0_10px_var(--color-teal)]" />
          <div className="font-display text-base font-bold text-ink sm:text-lg">{cap}</div>
        </div>
      )}

      <IncidentTheater
        state={state}
        meta={meta}
        wide={wide}
        idle={
          <div className="flex h-[240px] flex-col items-center justify-center gap-3 rounded-2xl border border-dashed border-line text-center">
            <span className="pulse-coral h-2.5 w-2.5 rounded-full bg-coral" />
            <div className="font-display text-xl font-bold">A bug is about to go live on {meta.feature_title || 'a feature deploy'}.</div>
            <p className="max-w-md text-sm text-mute">Replaying saved evidence: every event below happened in a real run.</p>
          </div>
        }
      />

      <div className="glass flex flex-wrap items-center gap-3 rounded-2xl px-4 py-3">
        <button
          onClick={() => {
            if (playhead >= dur) {
              setPlayhead(0)
              playheadRef.current = 0
            }
            setPlaying((p) => !p)
          }}
          className="flex h-10 w-10 items-center justify-center rounded-full bg-teal text-ground transition hover:brightness-110"
          aria-label={playing ? 'Pause' : 'Play'}
        >
          {playing ? (
            <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
              <path d="M6 4h4v16H6zM14 4h4v16h-4z" />
            </svg>
          ) : (
            <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
              <path d="M8 5v14l11-7-11-7Z" />
            </svg>
          )}
        </button>

        <input
          type="range"
          className="scrub min-w-[160px] flex-1"
          style={{ '--pct': `${pct}%` }}
          min="0"
          max={dur}
          step="10"
          value={Math.min(playhead, dur)}
          onChange={(e) => {
            const v = Number(e.target.value)
            setPlayhead(v)
            playheadRef.current = v
          }}
          aria-label="Replay timeline"
        />

        <span className="w-24 text-right font-mono text-xs text-mute">
          {fmtMs(playhead)} / {fmtMs(dur)}
        </span>

        {!compact && (
          <div className="flex items-center gap-1">
            {SPEEDS.map((s) => (
              <button
                key={s}
                onClick={() => setSpeed(s)}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-bold transition ${
                  speed === s ? 'bg-teal text-ground' : 'bg-panel2 text-mute hover:text-ink'
                }`}
              >
                {s}×
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
