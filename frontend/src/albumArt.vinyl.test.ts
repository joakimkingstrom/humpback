import { expect, it } from 'vitest'
import { isSpecialEdition, labelInset, recordInches, sleeveScale, vinylLook, vinylOf } from './albumArt'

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
  for (const title of [
    'OK Computer (Remastered)',
    'Dummy 25th Anniversary Edition',
    'Kid A: Deluxe',
    'Pablo Honey (Expanded)',
    'Bleach – Collector’s Edition',
  ])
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

it('presses about half of the last couple of decades on coloured vinyl, and a few older ones in one colour', () => {
  const share = (year: number | null) => {
    const pressed = Array.from({ length: 4000 }, (_, i) => vinylOf(10_000 + i * 97, 'An Album', year))
    return {
      coloured: pressed.filter((p) => p.coloured).length / pressed.length,
      kinds: new Set(pressed.filter((p) => p.coloured).map((p) => p.kind)),
    }
  }
  const recent = share(2015)
  expect(recent.coloured).toBeGreaterThan(0.44)
  expect(recent.coloured).toBeLessThan(0.56)
  expect(recent.kinds).toEqual(new Set([undefined])) // (any kind)
  const early = share(2002)
  expect(early.coloured).toBeGreaterThan(0.2)
  expect(early.coloured).toBeLessThan(0.3)
  for (const year of [1975, null]) {
    const old = share(year)
    expect(old.coloured).toBeGreaterThan(0.03)
    expect(old.coloured).toBeLessThan(0.1)
    expect(old.kinds).toEqual(new Set([0])) // (one colour only)
  }
  // The same every time for an album; a special edition always coloured.
  expect(vinylOf(42, 'An Album', 2015)).toEqual(vinylOf(42, 'An Album', 2015))
  expect(vinylOf(42, 'OK Computer (Remastered)', 1997).coloured).toBe(true)
})
