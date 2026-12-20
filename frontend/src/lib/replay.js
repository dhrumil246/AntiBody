// Turn a saved incident evidence object (GET /incidents/{id}) into the same
// event stream the live SSE endpoint emits, with millisecond offsets from t0.

export function parseDiff(diff) {
  const out = []
  for (const raw of String(diff || '').split('\n')) {
    if (raw === '') continue
    if (raw.startsWith('---') || raw.startsWith('+++') || raw.startsWith('@@')) {
      out.push({ kind: 'hdr', text: raw })
    } else if (raw.startsWith('+')) {
      out.push({ kind: 'add', text: raw })
    } else if (raw.startsWith('-')) {
      out.push({ kind: 'del', text: raw })
    } else {
      out.push({ kind: 'ctx', text: raw })
    }
  }
  return out
}

export function editsToDiff(edits) {
  const parts = []
  for (const e of edits || []) {
    parts.push(`--- a/${e.path}\n+++ b/${e.path}\n`)
    for (const line of String(e.old || '').split('\n')) {
      if (line !== '') parts.push(`-${line}\n`)
    }
    for (const line of String(e.new || '').split('\n')) {
      if (line !== '') parts.push(`+${line}\n`)
    }
  }
  return parts.join('')
}

export function featureTitle(slug) {
  const map = { gift_cards: 'Gift cards', wishlist: 'Wishlist', reviews: 'Product reviews' }
  return map[slug] || slug || ''
}

function mutantOf(deploy) {
  const m = deploy?.mutant
  if (!m) return null
  return {
    path: m.path,
    line: m.line,
    operator: m.operator,
    before: m.edit?.old ?? m.before,
    after: m.edit?.new ?? m.after,
    planted: !!m.planted,
  }
}

export function buildReplayTimeline(ev) {
  const timings = ev.timings || {}
  const incident = ev.incident || {}
  const deploy = ev.deploy || {}
  const candidates = ev.candidates || []
  const reports = ev.reports || []
  const winner = ev.winner || null
  const detectMs = timings.detect ?? 0
  // t0 epoch: detection happened detectMs after the break started
  const t0 = (incident.detected_at ?? 0) - detectMs / 1000
  const rel = (epoch) => Math.max(0, Math.round((epoch - t0) * 1000))

  const events = []
  const feature = deploy.feature || ''
  const title = ev.summary?.feature_title || featureTitle(feature)

  events.push({
    t: timings.inject ?? 0,
    type: 'injected',
    feature,
    feature_title: title,
    deploy_id: deploy.id || '',
    n: Math.max(candidates.length, 8),
    mutant: mutantOf(deploy),
    sources: ev.sources || {},
    memory: ev.memory && ev.memory.length
      ? { count: ev.memory.length, recalled: ev.memory }
      : { count: 0, recalled: [] },
  })
  events.push({
    t: detectMs,
    type: 'detected',
    incident: incident.id || '',
    samples: incident.samples || [],
    log_tail: incident.log_tail || '',
  })

  const arrival = {}
  for (const c of candidates) {
    const t = Math.min(rel(c.finished), timings.verified ?? Infinity)
    arrival[c.agent] = t
    const secs = Math.max((c.finished ?? 0) - (c.started ?? 0), 1e-3)
    events.push({
      t,
      type: 'candidate',
      agent: c.agent,
      tokens: c.tokens ?? 0,
      tok_s: Math.round((c.tokens ?? 0) / secs * 10) / 10,
      edits: (c.edits || []).length,
      error: c.error || null,
      diff: c.error ? '' : editsToDiff(c.edits),
      edit_list: c.error ? [] : c.edits || [],
      model: c.model || '',
    })
  }

  for (const r of reports) {
    const start = arrival[r.agent] ?? detectMs
    const t = r.passed ? (timings.verified ?? start) : Math.min(start + (r.ms || 0), timings.verified ?? Infinity)
    events.push({
      t,
      type: 'gates',
      agent: r.agent,
      gates: r.gates || {},
      passed: !!r.passed,
      reasons: r.reasons || {},
      details: r.details || {},
    })
  }

  if (winner) {
    events.push({ t: timings.verified ?? 0, type: 'verified', agent: winner.agent })
    events.push({
      t: timings.swapped ?? timings.verified ?? 0,
      type: 'swapped',
      incident: incident.id || '',
      feature,
      feature_title: title,
      winner: winner.agent,
      timings,
      winner_diff: ev.winner_diff || '',
      winner_edits: winner.edits || [],
    })
  } else {
    events.push({
      t: timings.swapped ?? timings.verified ?? 0,
      type: 'unhealed',
      incident: incident.id || '',
      feature,
      feature_title: title,
      timings,
    })
  }

  if (ev.pr?.url) {
    events.push({ t: (timings.swapped ?? timings.verified ?? 0) + 400, type: 'pr', status: 'opened', ...ev.pr })
  }

  events.sort((a, b) => a.t - b.t)
  const durationMs = Math.max(
    1000,
    (timings.swapped ?? timings.verified ?? 0) + 600,
  )
  return { events, durationMs, title, feature, incidentId: incident.id || '' }
}

// Given a playhead (ms since t0), return the theater state built from events up to it.
export function applyEventsUpTo(events, playheadMs) {
  const state = {
    stage: 'idle',
    injected: null,
    detected: null,
    samples: [],
    lanes: {},
    order: [],
    winner: null,
    swapped: null,
    unhealed: null,
    timings: {},
    featureTitle: '',
    feature: '',
    mutant: null,
    sources: {},
    pr: null,
    memory: { count: 0, recalled: [] },
  }
  for (const e of events) {
    if (e.t > playheadMs) break
    if (e.type === 'injected') {
      state.stage = 'injected'
      state.injected = e
      state.feature = e.feature
      state.featureTitle = e.feature_title
      state.mutant = e.mutant || null
      state.sources = e.sources || {}
      state.memory = e.memory || { count: 0, recalled: [] }
      state.pr = null
      state.lanes = {}
      state.order = []
      for (let i = 1; i <= (e.n || 0); i++) state.lanes['agent-' + i] = { agent: 'agent-' + i }
      state.winner = null
      state.swapped = null
      state.unhealed = null
      state.detected = null
      state.samples = []
      state.firstCandidate = null
      state.error = null
    } else if (e.type === 'detected') {
      state.stage = 'detected'
      state.detected = e
      state.samples = e.samples || []
    } else if (e.type === 'candidate') {
      state.stage = 'swarm'
      if (state.firstCandidate == null) state.firstCandidate = e.t
      if (!state.lanes[e.agent]) state.lanes[e.agent] = { agent: e.agent }
      Object.assign(state.lanes[e.agent], {
        arrived: true,
        tokens: e.tokens,
        tok_s: e.tok_s,
        edits: e.edits,
        error: e.error,
        diff: e.diff,
        editList: e.edit_list || [],
        model: e.model,
      })
      if (!state.order.includes(e.agent)) state.order.push(e.agent)
    } else if (e.type === 'gates') {
      if (!state.lanes[e.agent]) state.lanes[e.agent] = { agent: e.agent }
      Object.assign(state.lanes[e.agent], {
        gates: e.gates,
        passed: e.passed,
        reasons: e.reasons,
        details: e.details || {},
        gated: true,
      })
    } else if (e.type === 'verified') {
      state.stage = 'verified'
      state.winner = e.agent
    } else if (e.type === 'swapped') {
      state.stage = 'swapped'
      state.swapped = e
      state.winner = e.winner
      state.timings = e.timings || {}
    } else if (e.type === 'unhealed') {
      state.stage = 'unhealed'
      state.unhealed = e
      state.timings = e.timings || {}
    } else if (e.type === 'error') {
      state.stage = 'error'
      state.error = e.error
    } else if (e.type === 'pr') {
      state.pr = e
    }
  }
  return state
}

// Convert a live SSE event (from /events) into the canonical theater event shape.
export function liveEventToCanonical(ev) {
  const t = ev.ms ?? ev.t_ms ?? 0
  switch (ev.stage) {
    case 'injected':
      return { t, type: 'injected', feature: ev.feature, feature_title: ev.feature_title, n: ev.n, deploy_id: ev.deploy_id, mutant: ev.mutant || null, sources: ev.sources || {}, memory: ev.memory || { count: 0, recalled: [] } }
    case 'detected':
      return { t, type: 'detected', incident: ev.incident, samples: ev.samples || [] }
    case 'candidate':
      return { t, type: 'candidate', agent: ev.agent, tokens: ev.tokens, tok_s: ev.tok_s, edits: ev.edits, error: ev.error, diff: ev.diff || '', edit_list: ev.edit_list || [] }
    case 'gates':
      return { t, type: 'gates', agent: ev.agent, gates: ev.gates, passed: ev.passed, reasons: ev.reasons || {}, details: ev.details || {} }
    case 'verified':
      return { t, type: 'verified', agent: ev.agent }
    case 'swapped':
      return { t, type: 'swapped', incident: ev.incident, feature: ev.feature, feature_title: ev.feature_title, winner: ev.winner, timings: ev.timings || {} }
    case 'unhealed':
      return { t, type: 'unhealed', incident: ev.incident, feature: ev.feature, feature_title: ev.feature_title, timings: ev.timings || {} }
    case 'error':
      return { t, type: 'error', error: ev.error }
    case 'pr':
      return { t, type: 'pr', status: ev.status, kind: ev.kind, url: ev.url, title: ev.title, repo: ev.repo, error: ev.error, incident: ev.incident }
    default:
      return null
  }
}
