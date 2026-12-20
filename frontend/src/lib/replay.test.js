import { describe, expect, it } from 'vitest'
import { applyEventsUpTo, buildReplayTimeline, editsToDiff, liveEventToCanonical, parseDiff } from './replay.js'

const evidence = {
  incident: {
    id: 'inc-1',
    detected_at: 100.0,
    samples: [{ journey: 'cart_totals', method: 'GET', path: '/cart/1', status: 200, invariant: 'tax', detail: 'expected 2088', response: '{}' }],
    log_tail: '',
  },
  deploy: { id: 'reviews-1', feature: 'reviews' },
  winner: { agent: 'agent-1', model: 'nexus', edits: [{ path: 'shop/app.py', old: '    pass', new: '    return 1' }], started: 99.5, finished: 100.3, tokens: 120, error: null },
  candidates: [
    { agent: 'agent-1', model: 'nexus', edits: [{ path: 'shop/app.py', old: '    pass', new: '    return 1' }], started: 99.5, finished: 100.3, tokens: 120, error: null },
    { agent: 'agent-2', model: 'nexus', edits: [{ path: 'shop/app.py', old: 'x', new: 'y' }], started: 99.5, finished: 100.2, tokens: 90, error: null },
  ],
  reports: [
    { agent: 'agent-2', gates: { V1: true, V2: false, V3: false, V4: false, V5: false }, reasons: { V2: 'boom' }, passed: false, ms: 100 },
    { agent: 'agent-1', gates: { V1: true, V2: true, V3: true, V4: true, V5: true }, reasons: {}, passed: true, ms: 900 },
  ],
  timings: { inject: 500, detect: 900, first_candidate: 1200, verified: 2000, swapped: 2000 },
  summary: { feature_title: 'Product reviews' },
  winner_diff: '--- a/shop/app.py\n+++ b/shop/app.py\n-    pass\n+    return 1\n',
}

describe('parseDiff', () => {
  it('classifies add, del, ctx and header lines', () => {
    const lines = parseDiff(evidence.winner_diff)
    expect(lines.map((l) => l.kind)).toEqual(['hdr', 'hdr', 'del', 'add'])
  })
})

describe('editsToDiff', () => {
  it('builds a parseable diff from edits', () => {
    const d = editsToDiff([{ path: 'shop/a.py', old: 'a\nb', new: 'a\nc' }])
    expect(d).toContain('-b')
    expect(d).toContain('+c')
    expect(parseDiff(d).filter((l) => l.kind === 'add').length).toBe(2)
  })
})

describe('buildReplayTimeline', () => {
  const { events, durationMs } = buildReplayTimeline(evidence)

  it('orders events by time and ends with swap', () => {
    const times = events.map((e) => e.t)
    expect([...times].sort((a, b) => a - b)).toEqual(times)
    expect(events[events.length - 1].type).toBe('swapped')
    expect(durationMs).toBeGreaterThanOrEqual(2000)
  })

  it('derives candidate arrival times from finished epochs', () => {
    // t0 = detected_at - detect/1000 = 99.1s; agent-2 finished at 100.2 -> 1100ms
    const c2 = events.find((e) => e.type === 'candidate' && e.agent === 'agent-2')
    expect(c2.t).toBe(1100)
    expect(c2.tok_s).toBeCloseTo(90 / 0.7, 1)
  })

  it('replays to swapped state at the end', () => {
    const state = applyEventsUpTo(events, Infinity)
    expect(state.stage).toBe('swapped')
    expect(state.winner).toBe('agent-1')
    expect(state.lanes['agent-1'].passed).toBe(true)
    expect(state.lanes['agent-2'].passed).toBe(false)
    expect(state.featureTitle).toBe('Product reviews')
  })

  it('mid-way playhead shows partial state', () => {
    const early = applyEventsUpTo(events, 950)
    expect(early.stage).toBe('detected')
    expect(early.winner).toBeNull()
    expect(early.lanes['agent-1'].arrived).toBeUndefined()
  })

  it('handles unhealed incidents without a winner', () => {
    const bad = { ...evidence, winner: null, reports: [evidence.reports[0]], candidates: [evidence.candidates[1]] }
    const tl = buildReplayTimeline(bad)
    const state = applyEventsUpTo(tl.events, Infinity)
    expect(state.stage).toBe('unhealed')
    expect(state.winner).toBeNull()
  })

  it('handles empty reports', () => {
    const bare = { ...evidence, reports: [] }
    const tl = buildReplayTimeline(bare)
    expect(applyEventsUpTo(tl.events, Infinity).stage).toBe('swapped')
  })
})

describe('code surgery and PR fields', () => {
  const withExtras = {
    ...evidence,
    deploy: {
      ...evidence.deploy,
      mutant: { path: 'shop/pricing.py', line: 16, operator: 'off_by_one', before: 'a + 50', after: 'a + 51', planted: true },
    },
    sources: { 'shop/pricing.py': 'def tax(a):\n    return a + 51\n' },
    pr: { url: 'https://github.com/o/r/pull/1', kind: 'pr', repo: 'o/r', title: 'Antibody fix' },
  }

  it('replay carries the mutant, the sources and the PR link', () => {
    const { events } = buildReplayTimeline(withExtras)
    const state = applyEventsUpTo(events, Infinity)
    expect(state.mutant.line).toBe(16)
    expect(state.mutant.planted).toBe(true)
    expect(state.sources['shop/pricing.py']).toContain('a + 51')
    expect(state.pr.url).toBe('https://github.com/o/r/pull/1')
    expect(state.lanes['agent-1'].editList[0].new).toBe('    return 1')
  })

  it('live pr events map to canonical form', () => {
    const c = liveEventToCanonical({ stage: 'pr', status: 'opened', url: 'u', kind: 'pr', repo: 'o/r', title: 't', incident: 'inc-1' })
    expect(c).toMatchObject({ type: 'pr', status: 'opened', url: 'u', incident: 'inc-1' })
  })
})
