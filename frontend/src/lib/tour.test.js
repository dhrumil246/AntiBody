import { readFileSync, readdirSync } from 'node:fs'
import { expect, it } from 'vitest'
import { TOUR, cardPosition } from './tour.js'

const card = { width: 350, height: 200 }
const screen = { width: 1200, height: 800 }

it('points only at things that exist in the pages', () => {
  const dir = new URL('../components/', import.meta.url)
  const pages = readdirSync(dir).filter((f) => f.endsWith('.jsx')).map((f) => readFileSync(new URL(f, dir), 'utf8')).join()
  for (const s of TOUR) if (s.target) expect(pages).toContain(`data-tour="${s.target}"`)
})

it('keeps the card on screen and off the target', () => {
  expect(cardPosition(null, card, screen)).toEqual({ left: 425, top: 300 })
  expect(cardPosition({ left: 100, top: 100, width: 80, height: 40 }, card, screen)).toEqual({ left: 100, top: 154 })
  expect(cardPosition({ left: 1150, top: 700, width: 40, height: 40 }, card, screen)).toEqual({ left: 838, top: 486 })
  expect(cardPosition({ left: 20, top: 60, width: 300, height: 700 }, card, screen)).toEqual({ left: 334, top: 60 })
})
