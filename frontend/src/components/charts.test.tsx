import { expect, it } from 'vitest'
import { centreSize } from './charts'

it("keeps a donut's number inside its hole", () => {
  // (The compact donut's hole is 87 px across, the usual one's 105.)
  expect(centreSize('1,204', 87)).toBe(24) // (short: as large as ever)
  expect(centreSize('100,605', 87)).toBe(17)
  expect(centreSize('100,605', 105)).toBe(22)
  expect(centreSize('12,345,678,901', 87)).toBe(12) // (never unreadably small)
  // A digit is about 0.6 of the size wide: the number is narrower than the hole.
  for (const [text, hole] of [
    ['100,605', 87],
    ['1,000,000', 87],
    ['100,605', 105],
  ] as const)
    expect(text.length * 0.6 * centreSize(text, hole)).toBeLessThanOrEqual(hole)
})
