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

export async function fetchIncidentWithRetry(id, tries = 12) {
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
    for (const fn of listeners) fn(ev)
  }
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
