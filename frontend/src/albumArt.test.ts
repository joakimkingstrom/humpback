import { describe, expect, it } from 'vitest'
import {
  backLine,
  backRows,
  GLARES,
  glarePosition,
  glareStyle,
  plasticKind,
  SLEEVE_TYPES,
  SLEEVES,
  WEAR,
  wearLevel,
  wearName,
  wearRank,
} from './albumArt'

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
  expect(wearLevel(60, 0.99)).toBeGreaterThan(0.85) // the outline of the record shows from 0.85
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

it('gives an album the same kind of plastic sleeve and reflection every time, and all four kinds turn up', () => {
  expect(plasticKind(1234)).toEqual(plasticKind(1234))
  const kinds = new Set(Array.from({ length: 60 }, (_, i) => plasticKind(1000 + i * 37).type))
  expect([...kinds].sort()).toEqual([...SLEEVE_TYPES].sort())
  const glares = new Set(Array.from({ length: 60 }, (_, i) => plasticKind(1000 + i * 37).glare))
  expect(glares.size).toBe(GLARES.length)
})

it('has plastic that is bigger than the album, the flap sleeve most at the top', () => {
  for (const { pad } of Object.values(SLEEVES)) expect(pad.l + pad.r + pad.t + pad.b).toBeGreaterThan(0.05)
  expect(SLEEVES.flap.pad.t).toBeGreaterThan(SLEEVES.rigid.pad.t * 3)
})

it('slides the reflection with where the album stands, within the sleeve', () => {
  expect(glarePosition(0, 0)).toBeCloseTo(0.5)
  expect(glarePosition(3, 0)).toBeLessThan(glarePosition(-3, 0))
  expect(glarePosition(40, 90)).toBe(0)
  expect(glarePosition(-40, 90)).toBe(1)
  expect(glareStyle(1).backgroundPosition.match(/calc\(/g)).toHaveLength(2) // two layers
})

it('starts wear above the lower 60 % of the albums played', () => {
  expect(WEAR).toEqual({ from: 0.6, heavy: 0.9, worst: 0.98 })
})

describe('backRows', () => {
  it('lays the songs out in two sides, as the back draws them', () => {
    const rows = backRows(6)
    expect(rows.map((r) => r.side)).toEqual([0, 0, 0, 1, 1, 1])
    expect(rows[3]).toMatchObject({ k: 3, at: 0, x: 212, y: 98 })
    expect(rows[1].y - rows[0].y).toBe(rows[0].row)
  })
  it('stops at what fits', () => {
    expect(backRows(80)).toHaveLength(34)
    expect(backRows(0)).toEqual([])
  })
})

describe('the line by the barcode', () => {
  it('is the record label and the year (no ℗: the label may be wrong), else a made-up number', () => {
    expect(backLine(201, 'Virgin', 1998)).toBe('VIRGIN  ·  1998')
    expect(backLine(201, '  ', 1998)).toBe('PLX-201  ·  1998')
    expect(backLine(201, null, null)).toBe('PLX-201')
  })
})
