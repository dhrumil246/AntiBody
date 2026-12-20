import { useEffect, useRef } from 'react'
import { sfx } from '../lib/sound.js'
import { useTheme } from '../lib/theme.js'

// Sweep-style ECG for live traffic. Healthy: steady sinus rhythm. Failing requests: an
// irregular coral trace. Beat rate follows requests per second.

function complex(phase) {
  // one heartbeat, phase 0..1: P wave, QRS, T wave
  const g = (mu, s, a) => a * Math.exp(-((phase - mu) ** 2) / (2 * s * s))
  return g(0.12, 0.025, 0.12) - g(0.27, 0.008, 0.14) + g(0.3, 0.01, 1) - g(0.33, 0.01, 0.28) + g(0.55, 0.04, 0.24)
}

export default function Heartbeat({ rps = 0, errRate = 0, failing = false, total = 0, failed = 0, compact = false }) {
  const theme = useTheme()
  const canvas = useRef(null)
  const live = useRef({ rps, failing })
  live.current = { rps, failing }

  useEffect(() => {
    const el = canvas.current
    if (!el) return
    const ctx = el.getContext('2d')
    const css = getComputedStyle(el)
    const [paper, healthy, sick] = ['code', 'teal', 'coral'].map((c) => css.getPropertyValue(`--color-${c}`).trim())
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    let w = 0
    let h = 0
    const resize = () => {
      w = el.clientWidth
      h = el.clientHeight
      el.width = w * dpr
      el.height = h * dpr
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.fillStyle = paper
      ctx.fillRect(0, 0, w, h)
    }
    resize()
    const ro = 'ResizeObserver' in window ? new ResizeObserver(resize) : null
    ro?.observe(el)

    let raf = 0
    let x = 0
    let lastY = null
    let phase = 0
    let last = performance.now()
    let beatPlayed = false
    let irregular = 0
    const speed = 110 // px per second

    const frame = (now) => {
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      const { rps: r, failing: bad } = live.current
      const bpm = Math.max(58, Math.min(150, 62 + r * 0.55)) * (bad ? 1.35 : 1)
      const steps = Math.max(1, Math.round((speed * dt) / 1.5))
      for (let i = 0; i < steps; i++) {
        const sdt = dt / steps
        phase += (sdt * bpm) / 60 + (bad ? irregular * sdt : 0)
        if (phase >= 1) {
          phase -= 1
          beatPlayed = false
          irregular = bad ? (Math.random() - 0.5) * 1.6 : 0
        }
        let v = complex(phase)
        if (bad) v = v * (0.55 + Math.random() * 0.7) + (Math.random() - 0.5) * 0.12 + Math.sin(now / 37) * 0.05
        if (!beatPlayed && phase > 0.3) {
          beatPlayed = true
          sfx.beat(bad)
        }
        const y = h * 0.62 - v * h * 0.48
        const nx = x + (speed * sdt)
        // erase ahead of the write head
        ctx.fillStyle = paper
        ctx.fillRect(nx, 0, 14, h)
        ctx.strokeStyle = bad ? sick : healthy
        ctx.lineWidth = 1.8
        ctx.shadowColor = bad ? sick : healthy
        ctx.shadowBlur = theme === 'dark' ? 6 : 0
        if (lastY !== null && nx > x) {
          ctx.beginPath()
          ctx.moveTo(x, lastY)
          ctx.lineTo(nx, y)
          ctx.stroke()
        }
        ctx.shadowBlur = 0
        x = nx
        lastY = y
        if (x > w) {
          x = 0
          lastY = null
        }
      }
      raf = requestAnimationFrame(frame)
    }
    raf = requestAnimationFrame(frame)
    return () => {
      cancelAnimationFrame(raf)
      ro?.disconnect()
    }
  }, [theme])

  return (
    <div className="glass rounded-2xl p-4">
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <span className="text-sm font-bold text-ink">Traffic pulse</span>
        <span className="flex items-baseline gap-3 font-mono text-xs tabular-nums">
          <span className="text-teal">{rps.toFixed(1)} req/s</span>
          <span className={errRate > 0 ? 'text-coral' : 'text-mute'} title="Server errors only. A wrong total is still a 200.">{errRate.toFixed(2)}% 5xx</span>
        </span>
      </div>
      <canvas
        ref={canvas}
        className={`block w-full rounded-lg ${compact ? 'h-[84px]' : 'h-[112px]'}`}
        role="img"
        aria-label={failing ? 'Traffic pulse: irregular, requests are failing' : 'Traffic pulse: steady'}
      />
      {!compact && (
        <div className="mt-2 flex justify-between font-mono text-[11px] tabular-nums text-mute">
          <span>{total.toLocaleString()} requests</span>
          <span className={failed > 0 ? 'text-coral' : ''}>{failed.toLocaleString()} server errors</span>
        </div>
      )}
    </div>
  )
}
