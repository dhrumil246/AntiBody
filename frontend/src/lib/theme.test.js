import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { parseTheme } from './theme.js'

it('defaults to light unless dark was saved', () => {
  expect(parseTheme(null)).toBe('light')
  expect(parseTheme('something else')).toBe('light')
  expect(parseTheme('dark')).toBe('dark')
})

const css = readFileSync(new URL('../index.css', import.meta.url), 'utf8')

function palette(start) {
  const from = css.indexOf(start)
  const block = css.slice(from, css.indexOf('}', from))
  return Object.fromEntries([...block.matchAll(/--color-([\w-]+):\s*(#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]))
}

function luminance(hex) {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

describe.each([
  ['light', '@theme {'],
  ['dark', "[data-theme='dark'] {"],
])('%s palette', (_, start) => {
  const c = palette(start)

  it.each(['ink', 'mute', 'teal', 'coral', 'good', 'warn'])('%s text is readable', (name) => {
    for (const bg of ['ground', 'panel', 'panel2']) {
      expect(contrast(c[name], c[bg]), `${name} on ${bg}`).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('button and code text is readable', () => {
    expect(contrast(c['on-coral'], c.coral)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(c['on-good'], c.good)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(c.ground, c.teal)).toBeGreaterThanOrEqual(4.5)
    for (const k of ['str', 'num', 'kw', 'bi']) {
      expect(contrast(c[`code-${k}`], c.code), k).toBeGreaterThanOrEqual(4.5)
    }
  })
})
