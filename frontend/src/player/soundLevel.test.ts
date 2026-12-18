import { expect, it } from 'vitest'
import { along, fallTo, hold, HOLD_MS, within } from './soundLevel'

it('lets a bar rise at once, and fall at a steady rate', () => {
  expect(fallTo(-20, -6, 16)).toBe(-6)
  expect(fallTo(-6, -40, 500)).toBe(-18) // (24 dB a second)
  expect(fallTo(-6, -10, 1000)).toBe(-10) // (not past where it's going)
})

it('holds a peak a moment, then lets it fall', () => {
  const held = hold({ db: -20, since: 0 }, -3, 100, 16)
  expect(held).toEqual({ db: -3, since: 100 })
  expect(hold(held, -12, 100 + HOLD_MS - 1, 16)).toBe(held)
  expect(hold(held, -12, 100 + HOLD_MS + 500, 500).db).toBe(-12)
  expect(hold(held, -30, 100 + HOLD_MS + 250, 250).db).toBe(-9)
})

it('places a level along the meter', () => {
  expect(along(0)).toBe(1)
  expect(along(-30)).toBe(0.5)
  expect(along(-90)).toBe(0)
  expect(along(3)).toBe(1)
})

it('keeps a panel inside the window', () => {
  const size = { width: 320, height: 240 }
  const view = { width: 1000, height: 700 }
  expect(within({ x: 100.4, y: 50 }, size, view)).toEqual({ x: 100, y: 50 })
  expect(within({ x: -40, y: -10 }, size, view)).toEqual({ x: 8, y: 8 })
  expect(within({ x: 900, y: 600 }, size, view)).toEqual({ x: 672, y: 452 })
  // (A window smaller than the panel: its top left stays in sight.)
  expect(within({ x: 50, y: 50 }, size, { width: 200, height: 100 })).toEqual({ x: 8, y: 8 })
})
