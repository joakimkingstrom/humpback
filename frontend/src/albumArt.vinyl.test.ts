import { expect, it } from 'vitest'
import { isSpecialEdition, labelInset, recordInches, sleeveScale, vinylLook } from './albumArt'

it('presses albums on 12 inches, EPs and demos on 10, and singles on 7', () => {
  expect(recordInches('Album')).toBe(12)
  expect(recordInches(undefined)).toBe(12)
  expect(recordInches('Compilation')).toBe(12)
  expect(recordInches('Live')).toBe(12)
  expect(recordInches('EP')).toBe(10)
  expect(recordInches('Demo')).toBe(10)
  expect(recordInches('Single')).toBe(7)
  expect(sleeveScale(10)).toBeCloseTo(0.833, 2)
  expect(sleeveScale(7)).toBeCloseTo(0.583, 2)
})

it('presses special editions on colour vinyl', () => {
  for (const title of ['OK Computer (Remastered)', 'Dummy 25th Anniversary Edition', 'Kid A: Deluxe', 'Pablo Honey (Expanded)', 'Bleach – Collector’s Edition'])
    expect(isSpecialEdition(title), title).toBe(true)
  for (const title of ['OK Computer', 'Dummy', 'Edit', 'The Bends']) expect(isSpecialEdition(title), title).toBe(false)
})

it('looks the same every time for an album, black or in colour, and different across albums', () => {
  expect(vinylLook(5, false)).toBe(vinylLook(77, false)) // black is black
  expect(vinylLook(5, true)).toBe(vinylLook(5, true))
  const looks = new Set(Array.from({ length: 40 }, (_, i) => vinylLook(1000 + i * 37, true)))
  expect(looks.size).toBeGreaterThan(30)
  expect(vinylLook(5, true)).not.toBe(vinylLook(5, false))
})

it('has no gradient that blends colours into each other, and no ring by the label', () => {
  for (let i = 0; i < 40; i++) {
    const look = vinylLook(1000 + i * 37, true)
    expect(look).not.toMatch(/conic-gradient\(from \d+deg, hsl/)
    expect(look).not.toMatch(/31%|34%/) // the old run-out ring
  }
  expect(vinylLook(1, false)).not.toMatch(/31%|34%/)
})

it('keeps the label the same real size on every record', () => {
  // 32 % of a 12 inch record's width; a 10 inch is 12/10 of that, a 7 inch 12/7, of its own.
  expect(labelInset(12)).toBeCloseTo(34)
  expect(100 - 2 * labelInset(10)).toBeCloseTo(32 * 1.2)
  expect(100 - 2 * labelInset(7)).toBeCloseTo((32 * 12) / 7)
  // Its real width: share of the record times the record's inches is the same.
  for (const inches of [12, 10, 7]) expect(((100 - 2 * labelInset(inches)) / 100) * inches).toBeCloseTo(3.84)
})
