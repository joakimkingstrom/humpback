import { expect, it } from 'vitest'
import { heights, outline, rise } from './levels'

it('shapes a song’s levels: the loudest full height, the quietest a sliver', () => {
  const h = heights([-60, -30, -15, -6, -6.5])
  expect(h[3]).toBe(1)
  expect(h[0]).toBeCloseTo(0.06 ** 1.4)
  expect(h[2]).toBeGreaterThan(h[1])
  expect(h[4]).toBeLessThan(1)
  expect(heights([])).toEqual([])
})

it('draws it mirrored around the line', () => {
  expect(outline([0.5, 1], 10)).toBe('M0.00 0.500L10.00 0.000L10.00 2.000L0.00 1.500Z')
  expect(outline([])).toBe('')
})

it('rises one way for the bar: up from the line along the bottom, and back', () => {
  expect(rise([0.5, 1, 0.25], 100)).toBe('M0 1L0.00 0.500L50.00 0.000L100.00 0.750L100 1Z')
  expect(rise([])).toBe('')
})
