// What every page knows about this Antibody: its settings, measured numbers and the example project.
import { createContext, useContext } from 'react'

export const SiteContext = createContext({ config: null, benchmarks: [], example: null, showcase: null, back: null })
export const useSite = () => useContext(SiteContext)

const WORDS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve']

// count(8, 'agent') -> "eight agents"; before the number is known -> "agents"
export function count(n, noun) {
  if (n == null) return `${noun}s`
  return `${WORDS[n] ?? n.toLocaleString('en')} ${noun}${n === 1 ? '' : 's'}`
}

export const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1)

export function listOf(items, last = 'and') {
  return items.length < 2 ? items.join('') : `${items.slice(0, -1).join(', ')} ${last} ${items.at(-1)}`
}

const healTime = (i) => i.timings.swapped - i.timings.detect

// The saved incident to show first: a healed one that took as long as they usually do.
export function typicalIncident(incidents) {
  const healed = incidents.filter((i) => i.healed).sort((a, b) => healTime(a) - healTime(b))
  return healed[Math.floor((healed.length - 1) / 2)] || incidents[0] || null
}

// The saved run and model with the shortest median from detection to the repaired app.
export function fastestRun(benchmarks) {
  return benchmarks
    .flatMap((b) => b.models.map((m) => ({ ...m, platform: b.platform })))
    .filter((m) => m.detect_to_swap_ms != null)
    .sort((a, b) => a.detect_to_swap_ms - b.detect_to_swap_ms)[0]
}

// The first changed place of a diff, as it was and as it is after the fix.
export function diffSides(diff) {
  const before = []
  const after = []
  let path = ''
  let a = 0
  let b = 0
  let hunks = 0
  for (const line of String(diff || '').split('\n')) {
    const at = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(line)
    if (at) {
      if (++hunks > 1) break
      a = Number(at[1])
      b = Number(at[2])
    } else if (!hunks) {
      if (line.startsWith('+++ ')) path = line.slice(4).replace(/^b\//, '').trim()
    } else if (line.startsWith('-')) before.push({ n: a++, text: line.slice(1), changed: true })
    else if (line.startsWith('+')) after.push({ n: b++, text: line.slice(1), changed: true })
    else if (line.startsWith(' ')) {
      before.push({ n: a++, text: line.slice(1), changed: false })
      after.push({ n: b++, text: line.slice(1), changed: false })
    }
  }
  const all = [...before, ...after].filter((l) => l.text.trim())
  const indent = all.length ? Math.min(...all.map((l) => l.text.length - l.text.trimStart().length)) : 0
  const cut = (lines) => lines.map((l) => ({ ...l, text: l.text.slice(indent) }))
  return { path, before: cut(before), after: cut(after) }
}

// The easiest finding to understand: backed by a test, and the smallest change.
export function clearestFinding(workspace) {
  const size = (f) => f.diff.split('\n').filter((l) => /^[+-](?![+-])/.test(l)).length
  return (
    (workspace?.result?.findings || [])
      .filter((f) => f.diff && f.status !== 'suggested')
      .sort((x, y) => size(x) - size(y) || y.votes - x.votes)[0] || null
  )
}
