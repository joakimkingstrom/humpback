import { expect, it } from 'vitest'
import { isSpecialEdition, recordInches, sleeveScale, vinylLook } from './albumArt'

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
  const looks = new Set(Array.from({ length: 40 }, (_, i) => vinylLook(i + 1, true)))
  expect(looks.size).toBeGreaterThan(30)
  expect(vinylLook(5, true)).not.toBe(vinylLook(5, false))
  // All three kinds turn up: one colour, splattered (many radial blobs), swirled (a conic base).
  const all = [...looks]
  expect(all.some((l) => !l.includes('circle at') && !/hsl\([^)]*\), hsl\([^)]*\), hsl/.test(l))).toBe(true)
  expect(all.some((l) => (l.match(/circle at/g) ?? []).length >= 9)).toBe(true)
  expect(all.some((l) => /hsl\([^)]*\), hsl\([^)]*\), hsl/.test(l))).toBe(true)
})
