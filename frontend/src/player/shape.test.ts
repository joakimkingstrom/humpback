import { expect, it } from 'vitest'
import { curve, geometry, linePoints, playedPath } from './shape'

it('moves between the bar and the mini player along the tuned curve', () => {
  const c = curve()
  expect(c[0]).toBeGreaterThan(0)
  expect(c.at(-1)).toBe(1)
  expect(c.every((p, i) => i === 0 || p >= c[i - 1])).toBe(true) // only forwards
  expect(c.length).toBeGreaterThan(300) // (about half a second or more)
  expect(c.length).toBeLessThan(1500)

  // The bar: a straight line along the top edge; the mini player: a ring round the cover.
  const bar = linePoints(geometry(null, 1000))
  expect(bar.every(([, y]) => Math.abs(y - 0.5) < 1e-6)).toBe(true)
  expect(bar.at(-1)![0]).toBeCloseTo(1000, 0)
  const ring = linePoints(geometry('m', 1000))
  const [x0, y0] = ring[0]
  const [x1, y1] = ring.at(-1)!
  expect(Math.hypot(x1 - x0, y1 - y0)).toBeLessThan(1) // it closes
  expect(Math.min(...ring.map(([x]) => x))).toBeCloseTo(-2.5, 0) // just outside the cover
  expect(playedPath(ring, 0)).toBe('')
  expect(playedPath(ring, 0.5).startsWith('M')).toBe(true)
})
