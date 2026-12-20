import { useSyncExternalStore } from 'react'

// 'light' (Clinic) is the default; 'dark' is the original look. The choice is remembered.
const KEY = 'antibody-theme'
const listeners = new Set()

export function parseTheme(saved) {
  return saved === 'dark' ? 'dark' : 'light'
}

function readSaved() {
  try {
    return window.localStorage.getItem(KEY)
  } catch {
    return null // storage blocked
  }
}

let theme = parseTheme(typeof window === 'undefined' ? null : readSaved())

function apply() {
  if (typeof document !== 'undefined') document.documentElement.dataset.theme = theme
}
apply()

export function setTheme(next) {
  theme = parseTheme(next)
  apply()
  try {
    window.localStorage.setItem(KEY, theme)
  } catch {
    // storage blocked: the choice lasts until reload
  }
  for (const fn of listeners) fn()
}

function subscribe(fn) {
  listeners.add(fn)
  return () => listeners.delete(fn)
}

export function useTheme() {
  return useSyncExternalStore(subscribe, () => theme)
}
