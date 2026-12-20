import { expect, it } from 'vitest'
import { NODE, affectedBy, aroundBugs, bugTrail, buildDiagram, route } from './archmap.js'

const fn = (name, line, end, calls = [], route = null) => ({ name, line, end, calls, route })
const file = (path, functions = []) => ({ path, lines: 10, uses: [], functions })
const map = {
  files: [
    file('shop/app.py', [fn('checkout', 5, 20, [['shop/pricing.py', 'tax']], 'POST /checkout')]),
    file('shop/pricing.py', [fn('tax', 1, 4, [['shop/money.py', 'cents']])]),
    file('shop/money.py', [fn('cents', 1, 3)]),
    file('tools.py'),
  ],
  edges: [['shop/app.py', 'shop/pricing.py'], ['shop/pricing.py', 'shop/money.py']],
  external: [{ name: 'fastapi', used_by: ['shop/app.py'] }],
}
const bug = { path: 'shop/pricing.py', line: 3, title: 'Wrong tax' }
const at = (d, id) => d.nodes.find((n) => n.id === id)

it('marks the broken file and what depends on it, but nothing else', () => {
  const d = buildDiagram(map, [bug])
  expect(at(d, 'shop/pricing.py').state).toBe('bug')
  expect(at(d, 'shop/app.py').state).toBe('affected')
  expect(at(d, 'shop/money.py').state).toBe('ok')
  expect(at(d, 'tools.py').state).toBe('ok')
  expect(d.edges.filter((e) => e.spreads).map((e) => [e.from, e.to])).toEqual([['shop/app.py', 'shop/pricing.py']])
})

it('puts importers above what they import and never overlaps boxes', () => {
  for (const width of [300, 343, 900]) {
    const d = buildDiagram(map, [bug], { width })
    expect(at(d, 'shop/app.py').y).toBeLessThan(at(d, 'shop/pricing.py').y)
    expect(at(d, 'shop/pricing.py').y).toBeLessThan(at(d, 'shop/money.py').y)
    for (const a of d.nodes) {
      expect(a.x).toBeGreaterThanOrEqual(0)
      expect(a.x + d.boxWidth).toBeLessThanOrEqual(d.width)
      for (const b of d.nodes) {
        if (a.id < b.id) expect(a.y !== b.y || Math.abs(a.x - b.x) >= d.boxWidth).toBe(true)
      }
    }
  }
})

it('routes long lines around the boxes in between', () => {
  const row = NODE.h + NODE.gapY
  const placed = new Map([[row, [100, 100 + NODE.w + NODE.gapX]]])
  const through = Number(route(150, NODE.h, 150, row * 2, placed).match(/ ([\d.]+) [\d.]+V/)[1])
  expect(through).toBe(100 - NODE.gapX / 2)
})

it('can show only the part around the bug', () => {
  const part = aroundBugs(map, [{ path: 'shop/money.py', line: 1 }])
  expect(part.files.map((f) => f.path)).toEqual(['shop/pricing.py', 'shop/money.py'])
  expect(part.external).toEqual([])
})

it('leaves out shortcuts only in crowded diagrams, and only when a longer path exists', () => {
  const names = Array.from({ length: 12 }, (_, i) => `m${i}.py`)
  const chain = names.slice(1).map((n, i) => [names[i], n])
  const edges = [...chain, ['m0.py', 'm5.py'], ['m0.py', 'x.py']]
  const d = buildDiagram({ files: [...names, 'x.py'].map((p) => file(p)), edges, external: [] }, [])
  expect(d.edges).toHaveLength(edges.length - 1)
  expect(d.edges.some((e) => e.from === 'm0.py' && e.to === 'm5.py')).toBe(false)
})

it('copes with import loops', () => {
  const edges = [['a.py', 'b.py'], ['b.py', 'c.py'], ['c.py', 'a.py']]
  const d = buildDiagram({ files: ['a.py', 'b.py', 'c.py'].map((p) => file(p)), edges, external: [] }, [{ path: 'b.py', line: 1 }])
  expect(d.edges).toHaveLength(3)
  expect(d.nodes.every((n) => Number.isFinite(n.x) && Number.isFinite(n.y))).toBe(true)
  expect([...affectedBy(edges, ['b.py'])].sort()).toEqual(['a.py', 'c.py'])
})

it('folds a large project into folders but keeps the broken file visible', () => {
  const files = Array.from({ length: 40 }, (_, i) => file(`pkg/m${i}.py`))
  const big = { files, edges: [['pkg/m1.py', 'pkg/m2.py']], external: [] }
  const broken = { path: 'pkg/m2.py', line: 1 }
  const d = buildDiagram(big, [broken])
  expect(d.nodes.map((n) => n.id).sort()).toEqual(['folder:pkg', 'pkg/m2.py'])
  expect(at(d, 'folder:pkg').state).toBe('affected')
  expect(buildDiagram(big, [broken], { opened: ['pkg'] }).nodes).toHaveLength(40)
})

it('follows a bug through the functions around it', () => {
  const t = bugTrail(map, bug)
  expect(t.callers).toEqual([{ path: 'shop/app.py', name: 'checkout', route: 'POST /checkout' }])
  expect(t.broken.name).toBe('tax')
  expect(t.calls).toEqual([{ path: 'shop/money.py', name: 'cents' }])
  expect(bugTrail(map, { path: 'shop/pricing.py', line: 9 })).toBeNull()
})
