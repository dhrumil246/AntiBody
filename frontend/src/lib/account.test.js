import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'
import { accountOf, signInProblem, viewFrom } from './account.js'

it('knows who is signed in', () => {
  expect(accountOf(null).ready).toBe(false)
  expect(accountOf({ hosted: false }).signedIn).toBe(true)
  expect(accountOf({ hosted: true, login: null }).signedIn).toBe(false)
  expect(accountOf({ hosted: true, login: 'ann' })).toMatchObject({ signedIn: true, login: 'ann' })
})

it('explains every sign-in problem the server can send, and nothing else', () => {
  const server = readFileSync(new URL('../../../antibody/auth.py', import.meta.url), 'utf8')
  const codes = [...server.matchAll(/SignInError\("(\w+)"/g)].map((m) => m[1])
  expect(codes.length).toBeGreaterThan(3)
  for (const c of codes) expect(signInProblem(c)).not.toBe('')
  expect(signInProblem('constructor')).toBe('')
  expect(signInProblem('<b>hi')).toBe('')
  expect(signInProblem(null)).toBe('')
})

it('opens the page that the address names', () => {
  expect(viewFrom('')).toBe('home')
  expect(viewFrom('?view=signup')).toBe('signup')
  expect(viewFrom('?view=nope')).toBe('home')
  expect(viewFrom('?demo=1&view=live')).toBe('demo')
  expect(viewFrom('?replay=inc-1')).toBe('replays')
})
