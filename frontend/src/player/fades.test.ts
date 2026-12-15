import { expect, it } from 'vitest'
import type { QueueItem } from '../api/player'
import { fadeIn, fadeOut, fadePlan, gapless, handoverAfter, quietSpan, rampAt, skipFade } from './fades'

const song = (over: Partial<QueueItem>): QueueItem =>
  ({ item_id: 1, item_key: 1, title: 'x', album_item_key: 200, start_ramp: [], end_ramp: [], ...over }) as QueueItem
const on = { on: true, seconds: 15, onSkip: true }

it('finds how long an intro or an ending stays quiet', () => {
  // As Plex has them: -51 dB at the edge, -9.76 at 0.4 s, +3.05 at 8.5 s.
  const ramp = [
    [-51, 0],
    [-9.76, 0.4],
    [3.05, 8.5],
  ]
  expect(quietSpan(ramp, -9)).toBeCloseTo(0.4 + (0.76 / 12.81) * 8.1, 3)
  // Quieter still (the default): less of it counts.
  expect(quietSpan(ramp)).toBeCloseTo((39 / 41.24) * 0.4, 3)
  expect(quietSpan([[0, 0]])).toBe(0) // loud from the start
  expect(quietSpan([])).toBeNull()
  expect(
    quietSpan([
      [-30, 0],
      [-20, 6],
    ]),
  ).toBe(6) // quiet all along what's known
})

it('overlaps a quiet ending with a quiet intro, within the length set', () => {
  const out = song({
    album_item_key: 1,
    end_ramp: [
      [-40, 0],
      [-20, 3],
      [0, 6],
    ],
  }) // quiet for its last 4.65 s
  const into = song({
    album_item_key: 2,
    start_ramp: [
      [-40, 0],
      [-9, 2],
      [0, 4],
    ],
  }) // quiet for 2 s
  const plan = fadePlan(out, into, { ...on, quietEnd: -9, quietStart: -9 })!
  expect(plan.start).toBeCloseTo(6.65)
  expect(plan.out).toBeCloseTo(6.65)
  expect(plan.in).toBeCloseTo(4.65) // (its first 2 s are quiet anyway)
  // Never longer than set.
  expect(fadePlan(out, into, { ...on, seconds: 5, quietEnd: -9, quietStart: -9 })!.start).toBe(5)
  // Lower levels: less counts as quiet, so the next song comes in later (quiet for its last
  // 4.2 s, and its first 1.81 s).
  const later = fadePlan(out, into, { ...on, quietEnd: -12, quietStart: -12 })!
  expect(later.start).toBeCloseTo(4.2 + (28 / 31) * 2, 3)
  expect(later.in).toBeCloseTo(4.2, 3)
  expect(fadePlan(out, into, on)).toEqual(later) // (the default)
})

it('crossfades plainly without ramps, and not at all when off or on an album', () => {
  const a = song({ album_item_key: 1 })
  const b = song({ album_item_key: 2 })
  // (Short: a long one plays the two over each other, loud parts and all.)
  expect(fadePlan(a, b, on)).toEqual({ start: 3, out: 3, in: 3 })
  expect(fadePlan(a, b, { ...on, seconds: 2 })).toEqual({ start: 2, out: 2, in: 2 })
  expect(fadePlan(a, b, { ...on, on: false })).toBeNull()
  expect(gapless(a, song({ album_item_key: 1 }))).toBe(true)
  expect(fadePlan(a, song({ album_item_key: 1 }), on)).toBeNull()
})

it('fades a skip: the next song comes in as a sweet fade brings it in; the curves are even', () => {
  // Its ramp unknown: a plain crossfade, as long as the fade out.
  expect(skipFade(on)).toEqual({ out: 3, in: 3 })
  expect(skipFade(on, 'click', song({ start_ramp: [] }))).toEqual({ out: 3, in: 3 })
  // A quiet intro (2 s): it's quiet already, so it comes in over the rest of the fade; never
  // quicker than half a second.
  expect(
    skipFade(
      { ...on, skipSeconds: 5, quietStart: -9 },
      'click',
      song({
        start_ramp: [
          [-40, 0],
          [-9, 2],
          [0, 3],
        ],
      }),
    ),
  ).toEqual({ out: 5, in: 3 })
  expect(
    skipFade(
      on,
      'click',
      song({
        start_ramp: [
          [-40, 0],
          [-9, 8],
        ],
      }),
    ),
  ).toEqual({ out: 3, in: 0.5 })
  // Loud from its start: in over the whole fade.
  expect(skipFade(on, 'click', song({ start_ramp: [[0, 0]] }))).toEqual({ out: 3, in: 3 })
  expect(skipFade({ ...on, onSkip: false })).toBeNull()
  // A long press: as its own setting says (fading, unless said), for the skip fade's length.
  expect(skipFade({ ...on, onSkip: false }, 'hold')).toEqual({ out: 3, in: 3 })
  expect(skipFade({ ...on, onSkip: false, onHold: false }, 'hold')).toBeNull()
  expect(skipFade({ ...on, skipSeconds: 7 })).toEqual({ out: 7, in: 7 })
  expect(fadeOut(0)).toBe(1)
  expect(fadeIn(1)).toBe(1)
  expect(fadeOut(0.5) ** 2 + fadeIn(0.5) ** 2).toBeCloseTo(1)
})

it('reads a ramp between its points, and the song’s own level past them', () => {
  const ramp = [
    [-40, 0.25],
    [-20, 0.75],
    [-2, 1.25],
  ]
  expect(rampAt(ramp, 0.5)).toBeCloseTo(-30)
  expect(rampAt(ramp, 0)).toBe(-40)
  expect(rampAt(ramp, 5)).toBe(0)
  expect(rampAt([], 1)).toBe(0)
})

it('shows the incoming song once it’s the louder of the two', () => {
  // Even fades, nothing known of the songs: where the two curves cross (out × in / (out + in)).
  expect(handoverAfter({ start: 4, out: 4, in: 4 }, song({}), song({}))).toBeCloseTo(2, 1)
  expect(handoverAfter({ start: 6, out: 6, in: 3 }, song({}), song({}))).toBeCloseTo(2, 1)
  // An intro that starts very quietly (-30 dB for its first two seconds): later.
  const quietIntro = song({
    start_ramp: [
      [-30, 0],
      [-30, 2],
      [0, 2.5],
    ],
  })
  expect(handoverAfter({ start: 4, out: 4, in: 4 }, song({}), quietIntro)).toBeGreaterThan(2)
  // Never after the outgoing one has faded out.
  const silent = song({
    start_ramp: [
      [-90, 0],
      [-90, 30],
    ],
  })
  expect(handoverAfter({ start: 4, out: 4, in: 4 }, song({}), silent)).toBe(4)
})
