import { expect, it } from 'vitest'
import { clearestFinding, count, diffSides, fastestRun, listOf, typicalIncident } from './site.js'

const DIFF = `--- a/shop/app.py
+++ b/shop/app.py
@@ -206,3 +206,3 @@
     conn.close()
-    if prod is not None:
+    if prod is None:
         raise HTTPException(404)
`

it('writes numbers that come from the settings', () => {
  expect(count(8, 'agent')).toBe('eight agents')
  expect(count(1, 'gate')).toBe('one gate')
  expect(count(24, 'agent')).toBe('24 agents')
  expect(count(undefined, 'agent')).toBe('agents')
  expect(listOf(['Vitest', 'Jest', 'Mocha'], 'or')).toBe('Vitest, Jest or Mocha')
})

it('shows both sides of a fix', () => {
  const d = diffSides(DIFF)
  expect(d.path).toBe('shop/app.py')
  expect(d.before.map((l) => [l.n, l.text, l.changed])).toEqual([
    [206, 'conn.close()', false],
    [207, 'if prod is not None:', true],
    [208, '    raise HTTPException(404)', false],
  ])
  expect(d.after[1]).toEqual({ n: 207, text: 'if prod is None:', changed: true })
  expect(diffSides('').before).toEqual([])
})

it('picks examples from real results', () => {
  const inc = (id, ms, healed = true) => ({ id, healed, timings: { detect: 100, swapped: 100 + ms } })
  expect(typicalIncident([inc('slow', 9000), inc('usual', 2600), inc('fast', 900), inc('no', 5, false)]).id).toBe('usual')
  expect(typicalIncident([])).toBe(null)
  const finding = (title, status, extra = '') => ({ title, status, votes: 1, diff: DIFF + extra })
  const ws = { result: { findings: [finding('guess', 'suggested'), finding('long', 'tested', '+more\n'), finding('short', 'tested')] } }
  expect(clearestFinding(ws).title).toBe('short')
  expect(clearestFinding(null)).toBe(null)
  const run = (platform, ms) => ({ platform, models: [{ model: 'm', detect_to_swap_ms: ms }] })
  expect(fastestRun([run('Windows', 7000), run('macOS', 2600), run('x', null)]).platform).toBe('macOS')
})
