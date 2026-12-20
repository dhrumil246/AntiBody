// Steps of one check; keys match antibody/workspaces.py. Agents read while packages install and tests run.
export const STEPS = [
  ['pull', 'Getting the latest code from GitHub'],
  ['agents', 'Agents are reading the code'],
  ['setup', "Installing the project's packages"],
  ['tests', "Running the project's own tests"],
  ['verify', 'Testing every fix on a separate copy'],
]

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

export function checkSummary(r) {
  const t = r.tests
  const tests = {
    passed: () => `All ${t.passed} passed`,
    failed: () => `${t.failing.length} failed, ${t.passed} passed`,
    none: () => 'None found',
    timeout: () => 'Took too long',
    error: () => 'Could not run',
  }[t?.status]?.() ?? 'Not run'

  const count = (status) => r.findings.filter((f) => f.status === status).length
  const fixes = [
    [count('proven'), 'proven fix', 'proven fixes'],
    [count('tested'), 'tested fix', 'tested fixes'],
    [count('suggested'), 'suggestion', 'suggestions'],
  ].filter(([n]) => n)
  let title = 'No bugs found'
  let tone = 'good'
  if (fixes.length) title = fixes.map(([n, one, many]) => `${n} ${n === 1 ? one : many}`).join(', ')
  else if (!r.agents) title = 'Code not reviewed'
  else if (r.agents.failed === r.agents.asked) title = 'Review failed'
  else if (t?.status === 'failed') title = 'Tests fail, no fix found'
  else if (r.rejected) title = 'Possible bugs, but no fix passed testing'
  if (r.findings.length) tone = 'warn'
  else if (title !== 'No bugs found') tone = r.agents && !r.rejected ? 'coral' : 'warn'
  return { title, tone, tests }
}

// One point per past check, oldest first, for the health chart.
export function healthPoints(checks) {
  return [...checks].reverse().map((c) => {
    const n = (status) => c.findings.filter((f) => f.status === status).length
    return {
      id: c.id,
      when: c.checked_at,
      proven: n('proven'),
      tested: n('tested'),
      suggested: n('suggested'),
      failing: c.tests?.failing?.length ?? null,
      passed: c.tests?.passed ?? null,
    }
  })
}

// Tested fixes that can still go into one pull request together.
export const openFixes = (r) => r.findings.filter((f) => f.id && f.edits && !f.pr && !f.earlier && ['proven', 'tested'].includes(f.status))

// Why a fix can't become a pull request, or '' when it can. Older results have no id.
export function pullBlocked(ws, f) {
  if (!f.id || !f.edits) return 'Check again to be able to open a pull request'
  if (ws.can_push === false) return "Your GitHub account can't push to this repo"
  return ''
}

export function timeAgo(seconds, now = Date.now() / 1000) {
  const min = Math.floor((now - seconds) / 60)
  if (min < 1) return 'just now'
  if (min < 60) return `${min} min ago`
  if (min < 1440) return `${plural(Math.floor(min / 60), 'hour')} ago`
  return `${plural(Math.floor(min / 1440), 'day')} ago`
}
