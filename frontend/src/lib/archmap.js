// Turns a project map (antibody/project_map.py) and its bugs into a drawable diagram.
// Files sit above the files they import, so a bug can affect everything that leads down to it.

export const NODE = { w: 172, h: 66, gapX: 20, gapY: 58 }
const MAX_FILES_SHOWN = 30
export const CROWDED = 10 // above this, start with the part around the bug

const folderOf = (path) => path.split('/').slice(0, -1).slice(0, 2).join('/') || 'top folder'
export const fileName = (path) => {
  const parts = path.split('/')
  const name = parts.pop()
  return name === '__init__.py' && parts.length ? `${parts.pop()}/${name}` : name
}
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

// The function a line belongs to, or null for code outside functions.
export function functionAt(map, path, line) {
  const file = map?.files.find((f) => f.path === path)
  return file?.functions.find((fn) => fn.line <= line && line <= fn.end) || null
}

// Everything that uses these files, directly or through others.
export function affectedBy(edges, broken) {
  const seen = new Set(broken)
  const queue = [...broken]
  while (queue.length) {
    const at = queue.pop()
    for (const [from, to] of edges) {
      if (to === at && !seen.has(from)) {
        seen.add(from)
        queue.push(from)
      }
    }
  }
  for (const b of broken) seen.delete(b)
  return seen
}

// Only the files with a bug, and the files that touch them directly.
export function aroundBugs(map, bugs) {
  const broken = new Set(bugs.map((b) => b.path))
  const near = new Set(broken)
  for (const [a, b] of map.edges) {
    if (broken.has(a)) near.add(b)
    if (broken.has(b)) near.add(a)
  }
  return {
    files: map.files.filter((f) => near.has(f.path)),
    edges: map.edges.filter(([a, b]) => broken.has(a) || broken.has(b)),
    external: map.external.filter((e) => e.used_by.some((p) => broken.has(p))),
  }
}

// Leave out a line when a longer path already connects the same two boxes.
function withoutShortcuts(edges, layer) {
  const out = new Map()
  for (const [a, b] of edges) out.set(a, [...(out.get(a) || []), b])
  const reaches = (from, goal, seen = new Set()) =>
    (out.get(from) || []).some((n) => {
      if (n === goal) return true
      if (seen.has(n) || layer.get(n) >= layer.get(goal) || layer.get(n) <= layer.get(from)) return false
      seen.add(n)
      return reaches(n, goal, seen)
    })
  return edges.filter(([a, b]) => {
    if (layer.get(b) <= layer.get(a) + 1) return true
    return !out.get(a).some((n) => n !== b && layer.get(n) > layer.get(a) && layer.get(n) < layer.get(b) && reaches(n, b))
  })
}

function layersOf(ids, edges) {
  const out = new Map(ids.map((id) => [id, []]))
  for (const [a, b] of edges) out.get(a).push(b)
  // Drop the edges that close an import loop, then place each node below all its importers.
  const state = new Map()
  const order = []
  const parents = new Map(ids.map((id) => [id, []]))
  const visit = (id) => {
    state.set(id, 'open')
    for (const to of out.get(id)) {
      if (state.get(to) === 'open') continue
      parents.get(to).push(id)
      if (!state.has(to)) visit(to)
    }
    state.set(id, 'done')
    order.unshift(id)
  }
  const used = new Set(edges.map(([, b]) => b))
  for (const id of [...ids.filter((i) => !used.has(i)), ...ids]) if (!state.has(id)) visit(id)
  const layer = new Map()
  for (const id of order) layer.set(id, Math.max(-1, ...parents.get(id).map((p) => layer.get(p))) + 1)
  return { layer, parents }
}

function curve(x1, y1, x2, y2, start = false) {
  const mid = (y1 + y2) / 2
  return `${start ? `M${x1} ${y1}` : ''}C${x1} ${mid} ${x2} ${mid} ${x2} ${y2}`
}

// A line that skips rows goes through the gaps between boxes. Behind a box it would look as if
// it started there.
export function route(x1, y1, x2, y2, placed, w0 = NODE.w) {
  let d = `M${x1} ${y1}`
  let [x, y] = [x1, y1]
  for (const [rowY, xs] of [...placed].sort(([a], [b]) => a - b)) {
    if (rowY < y1 || rowY + NODE.h > y2) continue
    const want = x + ((x2 - x) * (rowY - y)) / (y2 - y)
    const gaps = [...xs.map((left) => left - NODE.gapX / 2), Math.max(...xs) + w0 + NODE.gapX / 2]
    const clear = xs.every((left) => want < left - 4 || want > left + w0 + 4)
    const gap = clear ? want : gaps.reduce((a, b) => (Math.abs(b - want) < Math.abs(a - want) ? b : a))
    d += `${curve(x, y, gap, rowY)}V${rowY + NODE.h}`
    x = gap
    y = rowY + NODE.h
  }
  return d + curve(x, y, x2, y2)
}

export function buildDiagram(map, bugs, { width = 900, changed = [], opened = [] } = {}) {
  // Narrower boxes on a phone, so two still fit side by side.
  const w0 = width < 420 ? Math.floor((width - NODE.gapX) / 2) : NODE.w
  const bugsIn = new Map()
  for (const b of bugs) bugsIn.set(b.path, [...(bugsIn.get(b.path) || []), b])
  const isChanged = new Set(changed)
  const isOpened = new Set(opened)
  const known = new Set(map.files.map((f) => f.path))

  // Large projects start as folders; a file with a bug always stays visible.
  const group = map.files.length > MAX_FILES_SHOWN
  const nodeOf = new Map(
    map.files.map((f) => {
      const folder = folderOf(f.path)
      return [f.path, group && !bugsIn.has(f.path) && !isOpened.has(folder) ? `folder:${folder}` : f.path]
    }),
  )
  const affectedFiles = affectedBy(map.edges, [...bugsIn.keys()].filter((p) => known.has(p)))

  const nodes = new Map()
  for (const f of map.files) {
    const id = nodeOf.get(f.path)
    const n = nodes.get(id) || { id, kind: id === f.path ? 'file' : 'folder', files: [], bugs: [], routes: 0 }
    n.files.push(f.path)
    n.bugs.push(...(bugsIn.get(f.path) || []))
    n.routes += f.functions.filter((fn) => fn.route).length
    n.affected = n.affected || affectedFiles.has(f.path)
    n.changed = n.changed || isChanged.has(f.path)
    n.unreadable = n.unreadable || !!f.unreadable
    nodes.set(id, n)
  }
  for (const n of nodes.values()) {
    const file = n.kind === 'file' && map.files.find((f) => f.path === n.id)
    n.label = file ? fileName(n.id) : `${n.id.slice(7)}/`
    n.sub = !file
      ? plural(n.files.length, 'file')
      : n.routes
        ? plural(n.routes, 'web route')
        : file.functions.length
          ? plural(file.functions.length, 'function')
          : plural(file.lines, 'line')
    n.state = n.bugs.length ? 'bug' : n.affected ? 'affected' : 'ok'
  }

  const seen = new Set()
  let edges = []
  const link = (from, to) => {
    const key = `${from}\n${to}`
    if (from === to || seen.has(key)) return
    seen.add(key)
    edges.push([from, to])
  }
  for (const [a, b] of map.edges) if (nodeOf.has(a) && nodeOf.has(b)) link(nodeOf.get(a), nodeOf.get(b))

  const ids = [...nodes.keys()]
  const linked = new Set(edges.flat())
  const { layer, parents } = layersOf(ids.filter((id) => linked.has(id)), edges)
  if (ids.length > CROWDED) edges = withoutShortcuts(edges, layer)
  const rows = []
  for (const [id, l] of layer) (rows[l] ||= []).push(id)
  const alone = ids.filter((id) => !linked.has(id))
  if (alone.length) rows.push(alone)

  for (const e of map.external) {
    const id = `external:${e.name}`
    nodes.set(id, { id, kind: 'external', label: e.name, sub: 'outside package', state: 'ok', files: [], bugs: [] })
    for (const p of e.used_by) if (nodeOf.has(p)) link(nodeOf.get(p), id)
  }
  if (map.external.length) rows.push(map.external.map((e) => `external:${e.name}`))

  const perRow = Math.max(1, Math.floor((width + NODE.gapX) / (w0 + NODE.gapX)))
  const total = Math.max(width, w0)
  let y = 0
  for (const row of rows) {
    // Keep a node near the files that import it, so fewer lines cross.
    const near = (id) => {
      const xs = (parents.get(id) || []).map((p) => nodes.get(p).x ?? total / 2)
      return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : total / 2
    }
    const sorted = [...row].sort((a, b) => near(a) - near(b) || a.localeCompare(b))
    for (let i = 0; i < sorted.length; i += perRow) {
      const part = sorted.slice(i, i + perRow)
      const w = part.length * w0 + (part.length - 1) * NODE.gapX
      part.forEach((id, k) => Object.assign(nodes.get(id), { x: (total - w) / 2 + k * (w0 + NODE.gapX), y }))
      y += NODE.h + NODE.gapY
    }
  }

  const placed = new Map()
  for (const n of nodes.values()) placed.set(n.y, [...(placed.get(n.y) || []), n.x])
  const hit = (id) => nodes.get(id).state !== 'ok'
  return {
    nodes: [...nodes.values()],
    edges: edges.map(([from, to]) => {
      const a = nodes.get(from)
      const b = nodes.get(to)
      const x1 = a.x + w0 / 2
      const x2 = b.x + w0 / 2
      const down = b.y > a.y
      const y1 = down ? a.y + NODE.h : a.y
      const y2 = down ? b.y : b.y + NODE.h
      return {
        from,
        to,
        // The way a bug travels: from the broken file up to everything that uses it.
        spreads: hit(from) && hit(to),
        d: down ? route(x1, y1, x2, y2, placed, w0) : curve(x1, y1, x2, y2, true),
      }
    }),
    boxWidth: w0,
    width: total,
    height: Math.max(0, y - NODE.gapY),
    grouped: group,
  }
}

// One bug step by step: who calls the broken function, and what it calls itself.
export function bugTrail(map, bug, most = 4) {
  const fn = functionAt(map, bug.path, bug.line)
  if (!fn) return null
  const callers = []
  for (const f of map.files) {
    for (const g of f.functions) {
      if (g.calls.some(([p, n]) => p === bug.path && n === fn.name)) callers.push({ path: f.path, name: g.name, route: g.route })
    }
  }
  const calls = fn.calls.map(([path, name]) => ({ path, name }))
  return {
    broken: { path: bug.path, name: fn.name, route: fn.route },
    callers: callers.slice(0, most),
    moreCallers: Math.max(0, callers.length - most),
    calls: calls.slice(0, most),
    moreCalls: Math.max(0, calls.length - most),
  }
}
