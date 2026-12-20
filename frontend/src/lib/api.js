import { useEffect, useRef, useState } from 'react'

export async function fetchIncidents() {
  const r = await fetch('/incidents')
  if (!r.ok) throw new Error('incidents failed')
  return r.json()
}

export async function fetchIncident(id) {
  const r = await fetch(`/incidents/${encodeURIComponent(id)}`)
  if (!r.ok) throw new Error('incident failed')
  return r.json()
}

export async function fetchIncidentWithRetry(id, tries = 24) {
  for (let i = 0; i < tries; i++) {
    try {
      return await fetchIncident(id)
    } catch (e) {
      if (i === tries - 1) throw e
      await new Promise((r) => setTimeout(r, 300))
    }
  }
}

export async function pressBreak() {
  const r = await fetch('/break', { method: 'POST' })
  return { status: r.status, body: await r.json().catch(() => ({})) }
}

export async function fetchConfig() {
  const r = await fetch('/config')
  if (!r.ok) throw new Error('config failed')
  return r.json()
}

// Public: saved benchmark runs, and the example project with its last check
const getJson = async (path) => {
  const r = await fetch(path)
  if (!r.ok) throw new Error(`${path} failed`)
  return r.json()
}
export const fetchStats = () => getJson('/stats')
export const fetchExample = () => getJson('/example')

export async function fetchPlantMenu(feature) {
  const r = await fetch(`/plant/${encodeURIComponent(feature)}`)
  if (!r.ok) throw new Error(`could not load the code for ${feature}`)
  return r.json()
}

// body: { feature, site_id } or { feature, custom: { path, line, text } }
export async function plantBug(body) {
  const r = await fetch('/plant', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
  return { status: r.status, body: await r.json().catch(() => ({})) }
}

export async function fetchPostmortem(id) {
  const r = await fetch(`/incidents/${encodeURIComponent(id)}/postmortem`)
  if (!r.ok) throw new Error('postmortem failed')
  return r.text()
}

async function workspaceCall(path = '', method = 'GET', body) {
  const r = await fetch(`/workspaces${path}`, {
    method,
    headers: body ? { 'content-type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = r.status === 204 ? null : await r.json().catch(() => ({}))
  if (!r.ok) {
    const e = new Error(typeof data?.detail === 'string' ? data.detail : 'Something went wrong. Try again.')
    e.status = r.status
    throw e
  }
  return data
}

export const fetchWorkspaces = () => workspaceCall()
export const fetchRepos = () => workspaceCall('/repos')
export const fetchWorkspace = (id) => workspaceCall(`/${encodeURIComponent(id)}`)
export const addWorkspace = (repo, trusted) => workspaceCall('', 'POST', { repo, trusted })
export const checkWorkspace = (id, options) => workspaceCall(`/${encodeURIComponent(id)}/check`, 'POST', options)
export const openPull = (id, finding) => workspaceCall(`/${encodeURIComponent(id)}/pull`, 'POST', { finding })
export const configureWorkspace = (id, options) => workspaceCall(`/${encodeURIComponent(id)}`, 'PATCH', options)
export const fetchHistory = (id) => workspaceCall(`/${encodeURIComponent(id)}/history`)
export const fetchPastCheck = (id, check) => workspaceCall(`/${encodeURIComponent(id)}/history/${encodeURIComponent(check)}`)
export const signOut = () => fetch('/auth/logout', { method: 'POST' })
export const removeWorkspace = (id) => workspaceCall(`/${encodeURIComponent(id)}`, 'DELETE')

// One shared SSE connection for the whole app. Every subscriber gets every
// event — two EventSources would split the server's single event queue.
const listeners = new Set()
const statusListeners = new Set()
let source = null
let connected = false

function setConnected(v) {
  connected = v
  for (const fn of statusListeners) fn(v)
}

function ensureStream() {
  if (source) return
  source = new EventSource('/events')
  source.onopen = () => setConnected(true)
  source.onerror = () => setConnected(false)
  source.onmessage = (e) => {
    let ev
    try {
      ev = JSON.parse(e.data)
    } catch {
      return
    }
    if (ev.stage === 'injected') incidentEvents = []
    if (ev.stage !== 'tick' && ev.stage !== 'customer') incidentEvents.push(ev)
    for (const fn of listeners) fn(ev)
  }
}

// Events of the current (or last) incident, so a view that mounts mid-incident catches up.
let incidentEvents = []
export function recentIncidentEvents() {
  return incidentEvents.slice()
}

export function useEventStream(onEvent) {
  const cbRef = useRef(onEvent)
  cbRef.current = onEvent
  const [conn, setConn] = useState(connected)

  useEffect(() => {
    const fn = (ev) => cbRef.current(ev)
    listeners.add(fn)
    statusListeners.add(setConn)
    ensureStream()
    setConn(connected)
    return () => {
      listeners.delete(fn)
      statusListeners.delete(setConn)
    }
  }, [])

  return conn
}
