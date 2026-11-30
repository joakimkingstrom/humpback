import { expect, it } from 'vitest'
import { WEAR, wearLevel, wearName, wearRank } from './albumArt'

it('wears none of the lower half of the albums played, and builds from the middle', () => {
  expect(wearLevel(1, 0)).toBe(0) // played once: the least
  expect(wearLevel(40, WEAR.from - 0.01)).toBe(0)
  expect(wearLevel(40, WEAR.from)).toBe(0)
  const quarterUp = wearLevel(40, 0.7)
  expect(quarterUp).toBeGreaterThan(0)
  expect(quarterUp).toBeLessThan(wearLevel(40, 0.85))
  expect(wearLevel(40, WEAR.heavy - 0.001)).toBeCloseTo(0.55, 1)
})

it('wears the top tenth heavily and the top twentieth the worst, to the most played', () => {
  expect(wearLevel(60, WEAR.heavy)).toBeCloseTo(0.55)
  expect(wearLevel(90, WEAR.worst)).toBeCloseTo(0.85)
  expect(wearLevel(300, 1)).toBe(1)
  expect(wearLevel(60, 0.97)).toBeGreaterThan(0.85) // the outline of the record shows from 0.85
})

it('does not wear an album with no plays, or no rank', () => {
  expect(wearLevel(0, 1)).toBe(0)
  expect(wearLevel(null, 1)).toBe(0)
  expect(wearLevel(5, null)).toBe(0)
  expect(wearLevel(5, undefined)).toBe(0)
})

it('names the wear, and says where the album stands when it shows', () => {
  expect(wearName(0, true)).toBe('Sealed')
  expect(wearName(0, false)).toBe('Mint')
  expect(wearName(0.2, false)).toBe('Very good')
  expect(wearName(0.5, false)).toBe('Good')
  expect(wearName(0.7, false)).toBe('Well loved')
  expect(wearName(0.95, false)).toBe('Worn out')
  expect(wearRank(0.3)).toBeNull()
  expect(wearRank(null)).toBeNull()
  expect(wearRank(0.96)).toBe('in your top 4 % of played albums')
  expect(wearRank(1)).toBe('in your top 1 % of played albums')
})
