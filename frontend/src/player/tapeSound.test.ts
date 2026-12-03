import { expect, it } from 'vitest'
import { TAPE_PRESETS, warmth } from './tapeSound'

it('warms the sound: a soft curve that rounds the peaks off, not a hard clip', () => {
  const c = warmth(TAPE_PRESETS.played.drive, TAPE_PRESETS.played.lopside, 101)
  expect(c[50]).toBeCloseTo(0, 5) // (silence stays silent)
  for (let k = 1; k < c.length; k++) expect(c[k]).toBeGreaterThan(c[k - 1])
  // Quiet parts lifted (the harmonics), the loud ones rounded off, not clipped flat.
  expect(c[60]).toBeGreaterThan(0.2)
  expect(c[100] - c[95]).toBeGreaterThan(0)
  expect(c[100] - c[95]).toBeLessThan(c[55] - c[50])
  // Lopsided: one side of the wave a little fuller than the other (even harmonics).
  expect(Math.abs(c[0])).toBeGreaterThan(c[100])
})

it('wears in order: the more played, the warmer, the softer the top and the more hiss', () => {
  const { chrome, played, loved } = TAPE_PRESETS
  expect(chrome.drive < played.drive && played.drive < loved.drive).toBe(true)
  expect(chrome.top > played.top && played.top > loved.top).toBe(true)
  expect(chrome.hiss < played.hiss && played.hiss < loved.hiss).toBe(true)
})
