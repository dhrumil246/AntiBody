import { useEffect, useRef } from 'react'

// Slow drifting "antibody" field behind the hero. Pure decoration, pauses when hidden.
export default function Background({ alert = false }) {
  const ref = useRef(null)
  const alertRef = useRef(alert)
  alertRef.current = alert

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
    let raf = 0
    let w = 0
    let h = 0
    const dpr = Math.min(window.devicePixelRatio || 1, 2)

    const resize = () => {
      w = canvas.clientWidth
      h = canvas.clientHeight
      canvas.width = w * dpr
      canvas.height = h * dpr
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    resize()
    window.addEventListener('resize', resize)

    const N = 46
    const pts = Array.from({ length: N }, (_, i) => ({
      x: Math.random() * w,
      y: Math.random() * h,
      vx: (Math.random() - 0.5) * 0.22,
      vy: (Math.random() - 0.5) * 0.22,
      r: 1.2 + Math.random() * 2.2,
      hue: i % 7 === 0 ? 'coral' : 'teal',
      phase: Math.random() * Math.PI * 2,
    }))

    let t = 0
    const draw = () => {
      t += 1
      ctx.clearRect(0, 0, w, h)
      const isAlert = alertRef.current
      for (const p of pts) {
        p.x += p.vx + Math.sin(t * 0.004 + p.phase) * 0.05
        p.y += p.vy + Math.cos(t * 0.004 + p.phase) * 0.05
        if (p.x < -20) p.x = w + 20
        if (p.x > w + 20) p.x = -20
        if (p.y < -20) p.y = h + 20
        if (p.y > h + 20) p.y = -20
      }
      // links
      for (let i = 0; i < N; i++) {
        for (let j = i + 1; j < N; j++) {
          const a = pts[i]
          const b = pts[j]
          const d = Math.hypot(a.x - b.x, a.y - b.y)
          if (d < 150) {
            const alpha = (1 - d / 150) * (isAlert ? 0.16 : 0.09)
            ctx.strokeStyle = isAlert
              ? `rgba(251,113,133,${alpha})`
              : `rgba(94,234,212,${alpha})`
            ctx.lineWidth = 1
            ctx.beginPath()
            ctx.moveTo(a.x, a.y)
            ctx.lineTo(b.x, b.y)
            ctx.stroke()
          }
        }
      }
      for (const p of pts) {
        const pulse = 0.55 + 0.45 * Math.sin(t * 0.03 + p.phase)
        const coral = p.hue === 'coral' || isAlert
        ctx.fillStyle = coral
          ? `rgba(251,113,133,${0.25 + pulse * 0.4})`
          : `rgba(94,234,212,${0.2 + pulse * 0.35})`
        ctx.beginPath()
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
        ctx.fill()
      }
      if (!reduce) raf = requestAnimationFrame(draw)
    }
    draw()
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
    }
  }, [])

  return (
    <canvas
      ref={ref}
      className="pointer-events-none absolute inset-0 h-full w-full opacity-70"
      aria-hidden="true"
    />
  )
}
