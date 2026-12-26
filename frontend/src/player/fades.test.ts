import { expect, it } from 'vitest'
import type { QueueItem } from '../api/player'
import { fadeIn, fadeOut, fadePlan, gapless, handoverAfter, musicFrom, musicUntil, quietSpan, rampAt, skipFade, talkTrimmed } from './fades'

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
  expect(quietSpan(ramp)).toBeCloseTo((31 / 41.24) * 0.4, 3)
  expect(quietSpan([[0, 0]])).toBe(0) // loud from the start
  // Humpback's own ramps: each half second's middle. Loud in the first: no quiet part.
  expect(
    quietSpan(
      [
        [-7, 0.25],
        [-2, 0.75],
      ],
      -30,
    ),
  ).toBe(0)
  expect(quietSpan([])).toBeNull()
  expect(
    quietSpan([
      [-30, 0],
      [-20, 6],
    ]),
  ).toBe(6) // quiet all along what's known
})

it('starts the next track in a quiet ending, by its own quiet intro, within the length set', () => {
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
  expect(plan).toEqual({ start: expect.closeTo(6.65) }) // (4.65 s of quiet ending, 2 s of intro)
  // Never longer than set.
  expect(fadePlan(out, into, { ...on, seconds: 5, quietEnd: -9, quietStart: -9 })!.start).toBe(5)
  // Lower levels: less counts as quiet, so the next song comes in later (quiet for its last
  // 4.2 s, and its first 1.81 s).
  const later = fadePlan(out, into, { ...on, quietEnd: -12, quietStart: -12 })!
  expect(later.start).toBeCloseTo(4.2 + (28 / 31) * 2, 3)
  expect(fadePlan(out, into, on)).toEqual(fadePlan(out, into, { ...on, quietEnd: -20, quietStart: -20 })) // (the default)
})

it('starts the next track where a long quiet ending begins, and fades that ending out', () => {
  // Two minutes of rain after the music (followed back that far: see humpback.levels).
  const rain = song({
    album_item_key: 1,
    end_ramp: [
      [-45, 0.25],
      [-44, 119.75],
      [-2, 120.25],
    ],
  })
  const into = song({
    album_item_key: 2,
    start_ramp: [
      [-40, 0],
      [-20, 3],
      [0, 4],
    ],
  }) // quiet for 3 s
  const plan = fadePlan(rain, into, on)!
  expect(plan.start).toBeCloseTo(120.04 + 3, 1)
  // The rain goes over the 15 seconds set, from where the next track's music comes in.
  expect(plan.cut).toEqual({ after: 3, seconds: 15 })
  // A quiet intro longer than the length set: no more of it under the music before than that.
  expect(fadePlan(rain, into, { ...on, seconds: 2 })!.cut).toEqual({ after: 2, seconds: 2 })
  // Quieter than the setting for less than the length set: it plays out, as ever.
  const shower = song({
    album_item_key: 3,
    end_ramp: [
      [-40, 0.25],
      [-30, 9.75],
      [0, 10.25],
    ],
  })
  expect(fadePlan(shower, into, on)!.cut).toBeUndefined()
})

it('starts the next track as the last ends without ramps, off, on an album, or with no quiet', () => {
  const a = song({ album_item_key: 1 })
  const b = song({ album_item_key: 2 })
  expect(fadePlan(a, b, on)).toBeNull()
  // A hard ending into a loud start: nothing to overlap, so no clash (it was half a second).
  const hard = song({
    end_ramp: [
      [-7, 0.25],
      [-3, 0.75],
    ],
  })
  const loud = song({
    album_item_key: 201,
    start_ramp: [
      [-2, 0.25],
      [-1, 0.75],
    ],
  })
  expect(fadePlan(hard, loud, { ...on, quietEnd: -30, quietStart: -30 })).toBeNull()
  // A loud start after a quiet ending: it starts where the ending falls below the setting.
  const fading = song({
    end_ramp: [
      [-60, 0.25],
      [-40, 0.75],
      [-20, 1.25],
    ],
  })
  expect(fadePlan(fading, loud, { ...on, quietEnd: -30, quietStart: -30 })!.start).toBeCloseTo(1, 3)
  expect(fadePlan(song({ album_item_key: 1, end_ramp: [[0, 0]] }), song({ album_item_key: 2, start_ramp: [[0, 0]] }), on)).toBeNull()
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

it('shows the incoming track once it’s the louder of the two', () => {
  const out = song({
    end_ramp: [
      [-40, 0],
      [-20, 3],
      [0, 6],
    ],
  })
  const into = song({
    start_ramp: [
      [-40, 0],
      [-9, 2],
      [0, 4],
    ],
  })
  // Where the outgoing track's ending falls below the incoming one's intro (just after 1.8 s).
  const at = handoverAfter({ start: 6 }, out, into)
  expect(at).toBeGreaterThan(1.8)
  expect(at).toBeLessThan(1.9)
  // Nothing known of either: at once.
  expect(handoverAfter({ start: 4 }, song({}), song({}))).toBe(0)
  // Never after the outgoing one ends.
  const silent = song({
    start_ramp: [
      [-90, 0],
      [-90, 30],
    ],
  })
  expect(handoverAfter({ start: 4 }, out, silent)).toBe(4)
})

it('skips talk at a track’s edges only when set, and never between tracks from one album', () => {
  const talky = song({ album_item_key: 201, music_from: 8, music_until: 180 })
  const [before, after] = [song({ album_item_key: 200 }), song({ album_item_key: 202 })]
  const skip = { skipTalk: true }
  expect(musicFrom(talky, before, skip)).toBe(8)
  expect(musicUntil(talky, after, skip)).toBe(180)
  expect(musicFrom(talky, null, skip)).toBe(8) // (first in the queue)
  // Off: it plays whole.
  expect(musicFrom(talky, before, {})).toBe(0)
  expect(musicUntil(talky, after, { skipTalk: false })).toBeNull()
  // Its album's track before it and after it: the talk is the album's.
  expect(musicFrom(talky, song({ album_item_key: 201 }), skip)).toBe(0)
  expect(musicUntil(talky, song({ album_item_key: 201 }), skip)).toBeNull()
  // Nothing heard: nothing cut.
  expect(musicFrom(song({ album_item_key: 201 }), before, skip)).toBe(0)
  expect(musicUntil(song({ album_item_key: 201 }), after, skip)).toBeNull()
})

it('takes a cut edge as loud right up to the cut, so the fades go by the music', () => {
  const quiet = [
    [-40, 0],
    [-30, 6],
  ]
  const talky = song({ album_item_key: 201, music_from: 8, music_until: 180, start_ramp: quiet, end_ramp: quiet })
  const [before, after] = [song({ album_item_key: 200 }), song({ album_item_key: 202 })]
  const cut = talkTrimmed(talky, before, after, { skipTalk: true })
  expect(quietSpan(cut.start_ramp)).toBe(0)
  expect(quietSpan(cut.end_ramp)).toBe(0)
  // Only the edge that's cut.
  const end = talkTrimmed(talky, song({ album_item_key: 201 }), after, { skipTalk: true })
  expect(end.start_ramp).toBe(quiet)
  expect(quietSpan(end.end_ramp)).toBe(0)
  expect(talkTrimmed(talky, before, after, {})).toBe(talky)
  // A track with its talk cut: the next starts as its music ends, with no overlap to make.
  expect(fadePlan(cut, song({ album_item_key: 202 }), on)).toBeNull()
})
