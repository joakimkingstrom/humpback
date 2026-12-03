import { expect, it } from 'vitest'
import { wheelGesture, WHEEL, type WheelConfig, type WheelInput } from './wheelGesture'

/** What the tests are written for (the app's own numbers are tuned in the mockup, and change). */
const TESTED: WheelConfig = { quiet: 120, chain: 380, growRatio: 1.6, growMin: 3, accel: 1, maxSteps: 8 }

/** A trackpad swipe, as macOS sends it: events every 16 ms, rising under the finger, then a
 * tail of momentum falling off (each event about 93 % of the last) until it's under a pixel. */
function swipe(start: number, sign = 1, peak = 90, decay = 0.93): WheelInput[] {
  const out: WheelInput[] = []
  let t = start
  for (const d of [4, 14, 38, peak]) out.push({ delta: sign * d, mode: 0, time: (t += 16) })
  for (let d = peak * decay; d >= 1; d *= decay) out.push({ delta: sign * Math.round(d), mode: 0, time: (t += 16) })
  return out
}
const end = (events: WheelInput[]) => events[events.length - 1].time

/** The albums moved by each swipe in the events (the nonzero answers). */
function moves(...runs: WheelInput[][]): number[] {
  const feed = wheelGesture({ ...TESTED })
  return runs.flat().map(feed).filter(Boolean)
}

it('moves one album for a swipe, however long its tail goes on', () => {
  const long = swipe(0, 1, 90, 0.97)
  expect(end(long)).toBeGreaterThan(2000) // two seconds and more
  expect(moves(long)).toEqual([1])
  expect(moves(swipe(0, -1))).toEqual([-1])
})

it('counts swipes with a pause between them as one album each', () => {
  const first = swipe(0)
  expect(moves(first, swipe(end(first) + 1500))).toEqual([1, 1])
})

it('builds up speed over swipes in quick succession', () => {
  const a = swipe(0)
  const b = swipe(end(a) + 200)
  const c = swipe(end(b) + 200)
  const d = swipe(end(c) + 200)
  expect(moves(a, b, c, d)).toEqual([1, 2, 3, 4])
})

it('tells a new flick during the tail of the last from the tail, and counts it', () => {
  const first = swipe(0)
  // The second starts while the first's tail is still going (its events fall, then grow).
  const second = swipe(first[30].time)
  const tail = first.slice(0, 31)
  expect(moves(tail, second)).toEqual([1, 2])
})

it('starts again from one after a rest, or in the other direction', () => {
  const a = swipe(0)
  const b = swipe(end(a) + 200)
  const c = swipe(end(b) + 2000)
  expect(moves(a, b, c)).toEqual([1, 2, 1])
  const back = swipe(end(b) + 200, -1)
  expect(moves(a, b, back)).toEqual([1, 2, -1])
})

it('moves a mouse wheel an album a notch, faster the quicker it is turned', () => {
  const notch = (time: number): WheelInput => ({ delta: 100, mode: 0, time })
  expect(moves([notch(0), notch(60), notch(120), notch(180)])).toEqual([1, 2, 3, 4])
  expect(moves([notch(0), notch(1500), notch(3000)])).toEqual([1, 1, 1])
  // Firefox: lines.
  const lines = (time: number): WheelInput => ({ delta: 3, mode: 1, time })
  expect(moves([lines(0), lines(700)])).toEqual([1, 1])
})

it('moves no more than the most at once', () => {
  const notch = (time: number): WheelInput => ({ delta: -100, mode: 0, time })
  const steps = moves([Array.from({ length: 20 }, (_, i) => notch(i * 50))].flat())
  expect(Math.min(...steps)).toBe(-8)
  expect(steps.at(-1)).toBe(-8)
})

it('ignores events with nothing in them', () => {
  expect(moves([{ delta: 0, mode: 0, time: 0 }])).toEqual([])
})

it('is tuned: the numbers in use are the ones chosen in the mockup', () => {
  expect(WHEEL).toEqual({ quiet: 70, chain: 200, growRatio: 1.5, growMin: 9, accel: 0.5, maxSteps: 8 })
})
