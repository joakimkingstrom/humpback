import { expect, it } from 'vitest'
import { adjustPixels, isPlain, PLAIN_LOGO } from './logoAdjust'

// The same pixels as the server's test (backend/tests/test_artist_art.py): the two must agree.
const pixels = () => new Uint8ClampedArray([200, 100, 50, 255, 100, 100, 100, 128, 250, 250, 250, 0])
const adjusted = (how: Partial<typeof PLAIN_LOGO>) => {
  const px = pixels()
  adjustPixels(px, { ...PLAIN_LOGO, ...how })
  return [...px]
}

it('adjusts a logo as the server does when it’s saved', () => {
  expect(isPlain(PLAIN_LOGO)).toBe(true)
  expect(isPlain({ ...PLAIN_LOGO, contrast: 1.2 })).toBe(false)
  expect(adjusted({ white: true }).slice(0, 8)).toEqual([255, 255, 255, 255, 255, 255, 255, 128])
  expect(adjusted({ greyscale: true }).slice(0, 4)).toEqual([124, 124, 124, 255])
  expect(adjusted({ invert: true }).slice(0, 4)).toEqual([55, 155, 205, 255])
  // Contrast round the visible part's mean grey (the see-through pixel left out).
  expect(adjusted({ contrast: 2 }).slice(0, 8)).toEqual([255, 88, 0, 255, 88, 88, 88, 128])
  expect(adjusted({ tint: '#0000ff' }).slice(0, 4)).toEqual([80, 40, 50, 255])
  expect(adjusted({ white: true, invert: true })[11]).toBe(0) // (see-through stays so)
})
