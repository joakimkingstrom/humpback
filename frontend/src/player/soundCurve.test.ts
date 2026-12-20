import { expect, it } from 'vitest'
import { dialColour, lineStops, soundBars } from './soundCurve'

const LEVELS = Array.from({ length: 300 }, (_, i) => (i < 150 ? -30 : -5))

it('draws nothing without levels or without a curve of either dial', () => {
  expect(soundBars([], { heavy: '0459' })).toEqual([])
  expect(soundBars(LEVELS, undefined)).toEqual([])
  expect(soundBars(LEVELS, {})).toEqual([])
})

it('makes heavy stretches wide and energetic ones red, each bar in its own slot', () => {
  // Soft and calm for the first half, heavy and energetic for the second.
  const bars = soundBars(LEVELS, { heavy: '0099', energy: '0099' }, 100)
  expect(bars).toHaveLength(100)
  const [first, last] = [bars[10], bars[90]]
  expect(first.width).toBeLessThan(last.width / 3)
  expect(last.width).toBeLessThan(10) // (never the whole slot: bars stay apart)
  expect(first.height).toBeLessThan(last.height)
  expect(first.fill).toBe(dialColour(0))
  expect(last.fill).toBe(dialColour(1))
  // Its place in time doesn't move with its width: the middle of its slot.
  expect(first.x + first.width / 2).toBeCloseTo(105)
  expect(last.x + last.width / 2).toBeCloseTo(905)
})

it('uses what there is: one dial alone', () => {
  const heavy = soundBars(LEVELS, { heavy: '09' }, 10)
  expect(heavy[0].fill).toBeNull() // (the accent colour)
  expect(heavy[0].width).toBeLessThan(heavy[9].width)
  const energy = soundBars(LEVELS, { energy: '09' }, 10)
  expect(energy[0].width).toBe(energy[9].width)
  expect(energy[0].fill).not.toBe(energy[9].fill)
})

it('goes from blue through amber to red', () => {
  expect(dialColour(0)).toBe('rgb(76,187,108)')
  expect(dialColour(0.5)).toBe('rgb(242,173,69)')
  expect(dialColour(1)).toBe('rgb(229,72,47)')
  expect(dialColour(7)).toBe(dialColour(1))
})

it('colours the play bar’s line by the energy along the track, faded from one colour to the next', () => {
  expect(lineStops(undefined)).toEqual([])
  expect(lineStops({ heavy: '0099' })).toEqual([]) // (no energy curve: the accent line, as ever)
  const stops = lineStops({ energy: '0000099999' }, 21)
  expect(stops).toHaveLength(21)
  expect(stops[0]).toEqual({ offset: 0, colour: dialColour(0) })
  expect(stops[20]).toEqual({ offset: 1, colour: dialColour(1) })
  // Where it changes, a colour between the two rather than a jump.
  const middle = stops[10].colour
  expect(middle).not.toBe(dialColour(0))
  expect(middle).not.toBe(dialColour(1))
})
