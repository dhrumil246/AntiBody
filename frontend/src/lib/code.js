// Python highlighting and line arithmetic for the code views.

const KEYWORDS = new Set(
  'def return if elif else for in not and or is None True False import from class raise with as try except finally while pass lambda async await yield global continue break del'.split(
    ' ',
  ),
)
const BUILTINS = new Set(
  'len sum min max dict list int str round sorted set tuple float bool range enumerate zip print isinstance any all next abs'.split(
    ' ',
  ),
)

const TOKEN =
  /(#.*$)|([rbfu]{0,2}"(?:[^"\\]|\\.)*"|[rbfu]{0,2}'(?:[^'\\]|\\.)*')|(@[\w.]+)|(\b\d+(?:\.\d+)?\b)|(\b[A-Za-z_]\w*\b)|(\s+)|(.)/g

// -> [{ t: text, k: kind }] for one line; kinds: com str dec num kw bi fn id op ws
export function tokenizeLine(line) {
  const out = []
  let prevKw = ''
  TOKEN.lastIndex = 0
  let m
  while ((m = TOKEN.exec(line)) !== null) {
    if (m[0] === '') break
    let k = 'op'
    if (m[1]) k = 'com'
    else if (m[2]) k = 'str'
    else if (m[3]) k = 'dec'
    else if (m[4]) k = 'num'
    else if (m[5]) {
      if (KEYWORDS.has(m[5])) k = 'kw'
      else if (prevKw === 'def' || prevKw === 'class') k = 'fn'
      else if (BUILTINS.has(m[5])) k = 'bi'
      else k = 'id'
    } else if (m[6]) k = 'ws'
    if (k !== 'ws') prevKw = k === 'kw' ? m[5] : ''
    out.push({ t: m[0], k })
  }
  return out
}

export const TOKEN_CLASS = {
  com: 'text-mute/70 italic',
  str: 'text-[#e6cf95]',
  dec: 'text-teal',
  num: 'text-[#b4bcff]',
  kw: 'text-[#8fd8cf]',
  bi: 'text-[#9fc3ec]',
  fn: 'text-ink font-semibold',
  id: 'text-ink/85',
  op: 'text-mute',
  ws: '',
}

export function splitLines(src) {
  const lines = String(src || '').replace(/\r\n/g, '\n').split('\n')
  if (lines.length && lines[lines.length - 1] === '') lines.pop()
  return lines
}

// 1-based line where `snippet` starts in `src`, or null.
export function lineOf(src, snippet) {
  const s = String(src || '').replace(/\r\n/g, '\n')
  const n = String(snippet || '').replace(/\r\n/g, '\n')
  if (!n) return null
  const i = s.indexOf(n)
  if (i < 0) return null
  return s.slice(0, i).split('\n').length
}

// The lines a before->after edit changes, located in `src` (which holds `after`).
// -> { start, end, removed: [text], added: [text] } with 1-based inclusive range of added
// lines; when lines were only removed, end = start - 1 and the ghost sits before `start`.
export function editSpan(src, before, after) {
  const at = lineOf(src, after)
  if (at == null) return null
  const a = String(before || '').replace(/\r\n/g, '\n').split('\n')
  const b = String(after || '').replace(/\r\n/g, '\n').split('\n')
  let p = 0
  while (p < a.length && p < b.length && a[p] === b[p]) p++
  let s = 0
  while (s < a.length - p && s < b.length - p && a[a.length - 1 - s] === b[b.length - 1 - s]) s++
  const removed = a.slice(p, a.length - s)
  const added = b.slice(p, b.length - s)
  const start = at + p
  return { start, end: start + added.length - 1, removed, added }
}

export function shortPath(p) {
  return String(p || '').replace(/^shop\//, '')
}
