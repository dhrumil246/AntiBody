import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { TOUR, cardPosition } from '../lib/tour.js'

const GAP = 8

// The first visible element marked data-tour="name"; some are hidden on small screens.
function findTarget(name) {
  if (!name) return null
  return [...document.querySelectorAll(`[data-tour="${name}"]`)].find((el) => el.getClientRects().length) || null
}

export default function Tour({ onView, onClose }) {
  const [i, setI] = useState(0)
  const [box, setBox] = useState(null)
  const [pos, setPos] = useState(null)
  const card = useRef(null)
  const next = useRef(null)
  const step = TOUR[i]
  const last = i === TOUR.length - 1

  useEffect(() => {
    onView(step.view)
    next.current?.focus({ preventScroll: true })
  }, [step, onView])

  // Follow the target: it may load late, move with the page or change size.
  useLayoutEffect(() => {
    let raf = 0
    let scrolledTo = null
    let before = ''
    const follow = () => {
      raf = requestAnimationFrame(follow)
      const el = findTarget(step.target)
      if (el && el !== scrolledTo) {
        scrolledTo = el
        const r = el.getBoundingClientRect()
        if (r.top < 0 || r.bottom > window.innerHeight) el.scrollIntoView({ block: 'center' })
      }
      const r = el?.getBoundingClientRect()
      const b = r && { left: r.left - GAP, top: r.top - GAP, width: r.width + GAP * 2, height: r.height + GAP * 2 }
      const size = { width: card.current.offsetWidth, height: card.current.offsetHeight }
      const p = cardPosition(b, size, { width: window.innerWidth, height: window.innerHeight })
      const now = JSON.stringify([b, p])
      if (now === before) return
      before = now
      setBox(b || null)
      setPos(p)
    }
    follow()
    return () => cancelAnimationFrame(raf)
  }, [step])

  useEffect(() => {
    const onKey = (e) => {
      // Keep keys away from the page behind, where B breaks the app.
      e.stopPropagation()
      if (e.key === 'Escape') onClose()
      else if (e.key === 'ArrowRight') setI((n) => Math.min(n + 1, TOUR.length - 1))
      else if (e.key === 'ArrowLeft') setI((n) => Math.max(n - 1, 0))
      else if (e.key === 'Tab') {
        const buttons = [...card.current.querySelectorAll('button')]
        const at = buttons.indexOf(document.activeElement)
        e.preventDefault()
        buttons[(at + (e.shiftKey ? -1 : 1) + buttons.length) % buttons.length].focus()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [onClose])

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="tour-title" className="fixed inset-0 z-50">
      {box ? (
        <div
          className="pointer-events-none absolute rounded-2xl ring-2 ring-teal motion-safe:transition-all motion-safe:duration-300"
          style={{ ...box, boxShadow: '0 0 0 200vmax rgb(4 14 17 / 0.6)' }}
        />
      ) : (
        <div className="absolute inset-0" style={{ background: 'rgb(4 14 17 / 0.6)' }} />
      )}
      <div
        ref={card}
        style={pos ? { left: pos.left, top: pos.top } : { visibility: 'hidden' }}
        className="absolute w-[min(22rem,calc(100vw-24px))] rounded-2xl border border-line bg-panel p-5 text-ink motion-safe:transition-[left,top] motion-safe:duration-300"
      >
        <h2 id="tour-title" className="font-display text-lg font-bold leading-snug">
          {step.title}
        </h2>
        <p aria-live="polite" className="mt-2 text-[13px] leading-relaxed text-ink/85">
          {step.text}
        </p>
        <div className="mt-5 flex items-center justify-between gap-3">
          <span className="text-xs tabular-nums text-mute">
            {i + 1} of {TOUR.length}
          </span>
          <div className="flex items-center gap-2">
            {!last && (
              <button onClick={onClose} className="px-2 py-2 text-xs text-mute transition hover:text-ink">
                Skip
              </button>
            )}
            {i > 0 && (
              <button
                onClick={() => setI(i - 1)}
                className="rounded-xl border border-line px-3.5 py-2 text-xs font-bold text-mute transition hover:text-ink"
              >
                Back
              </button>
            )}
            <button
              ref={next}
              onClick={() => (last ? onClose() : setI(i + 1))}
              className="rounded-xl bg-teal px-4 py-2 text-xs font-bold text-ground transition hover:brightness-110"
            >
              {last ? 'Done' : i === 0 ? 'Show me' : 'Next'}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
