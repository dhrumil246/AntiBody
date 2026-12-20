import { expect, it } from 'vitest'
import { checkSummary, pullBlocked, timeAgo } from './workspaces.js'

const base = { findings: [], agents: { asked: 8, failed: 0 }, tests: { status: 'passed', passed: 4, failing: [] } }
const title = (extra) => checkSummary({ ...base, ...extra }).title

it('never says the code is fine when nobody reviewed it', () => {
  expect(title({})).toBe('No bugs found')
  expect(title({ rejected: 2 })).toBe('Possible bugs, but no fix passed testing')
  expect(title({ agents: null })).toBe('Code not reviewed')
  expect(title({ agents: { asked: 8, failed: 8 } })).toBe('Review failed')
  expect(title({ tests: { status: 'failed', passed: 1, failing: ['a'] } })).toBe('Tests fail, no fix found')
})

it('offers a pull request only when one can be opened', () => {
  const f = { id: 'a', edits: [] }
  expect(pullBlocked({ can_push: true }, f)).toBe('')
  expect(pullBlocked({ can_push: false }, f)).toMatch(/can't push/)
  expect(pullBlocked({ can_push: true }, {})).toMatch(/Check again/)
})

it('keeps proven, tested and suggested fixes apart', () => {
  const p = { status: 'proven' }
  const s = { status: 'suggested' }
  const t = { status: 'tested' }
  expect(title({ findings: [t, t, p] })).toBe('1 proven fix, 2 tested fixes')
  expect(title({ findings: [p] })).toBe('1 proven fix')
  expect(title({ findings: [p, p, s] })).toBe('2 proven fixes, 1 suggestion')
  expect(title({ findings: [s, s] })).toBe('2 suggestions')
})

it('describes the tests and the time', () => {
  expect(checkSummary(base).tests).toBe('All 4 passed')
  expect(checkSummary({ ...base, tests: null }).tests).toBe('Not run')
  expect(timeAgo(1000, 1030)).toBe('just now')
  expect(timeAgo(0, 7200)).toBe('2 hours ago')
})
