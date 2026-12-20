// Small WebAudio score for the incident: heartbeat, alarm, swarm ticks, gate chimes, heal chord.
// Off until the viewer turns it on (browsers need a gesture to start audio anyway).

const KEY = 'antibody-sound'
let ctx = null
let master = null
let enabled = typeof localStorage !== 'undefined' && localStorage.getItem(KEY) === 'on'
const listeners = new Set()

function audio() {
  if (!ctx) {
    const AC = window.AudioContext || window.webkitAudioContext
    if (!AC) return null
    ctx = new AC()
    master = ctx.createGain()
    master.gain.value = 0.9
    master.connect(ctx.destination)
  }
  if (ctx.state === 'suspended') ctx.resume()
  return ctx
}

export function soundEnabled() {
  return enabled
}

export function setSound(on) {
  enabled = on
  try {
    localStorage.setItem(KEY, on ? 'on' : 'off')
  } catch {
    /* private mode */
  }
  if (on) audio()
  for (const fn of listeners) fn(on)
  if (on) chime([660, 990], 0.05)
}

export function onSoundChange(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

function tone(freq, { at = 0, dur = 0.12, type = 'sine', gain = 0.06, slide = null } = {}) {
  if (!enabled) return
  const c = audio()
  if (!c) return
  const t = c.currentTime + at
  const o = c.createOscillator()
  const g = c.createGain()
  o.type = type
  o.frequency.setValueAtTime(freq, t)
  if (slide) o.frequency.exponentialRampToValueAtTime(slide, t + dur)
  g.gain.setValueAtTime(0.0001, t)
  g.gain.exponentialRampToValueAtTime(gain, t + 0.008)
  g.gain.exponentialRampToValueAtTime(0.0001, t + dur)
  o.connect(g)
  g.connect(master)
  o.start(t)
  o.stop(t + dur + 0.02)
}

function chime(freqs, gap = 0.07, opts = {}) {
  freqs.forEach((f, i) => tone(f, { at: i * gap, dur: 0.5, gain: 0.05, ...opts }))
}

export const sfx = {
  beat: (distressed) =>
    distressed
      ? tone(220, { dur: 0.09, type: 'triangle', gain: 0.05 })
      : tone(880, { dur: 0.07, gain: 0.035 }),
  inject: () => tone(120, { dur: 0.5, type: 'sawtooth', gain: 0.05, slide: 60 }),
  alarm: () => {
    for (let i = 0; i < 3; i++) {
      tone(740, { at: i * 0.28, dur: 0.13, type: 'square', gain: 0.025 })
      tone(554, { at: i * 0.28 + 0.14, dur: 0.13, type: 'square', gain: 0.025 })
    }
  },
  candidate: () => tone(1320, { dur: 0.04, type: 'triangle', gain: 0.03 }),
  gateFail: () => tone(196, { dur: 0.16, type: 'triangle', gain: 0.04, slide: 150 }),
  gatePass: () => chime([784, 1175], 0.06),
  heal: () => chime([523, 659, 784, 1047, 1319], 0.09, { dur: 1.2, gain: 0.045 }),
  rollback: () => chime([440, 349, 262], 0.16, { type: 'triangle', dur: 0.6 }),
  plant: () => tone(300, { dur: 0.25, type: 'sawtooth', gain: 0.035, slide: 90 }),
}
