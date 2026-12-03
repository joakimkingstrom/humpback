import { expect, it } from 'vitest'
import { asAlbum, gainOf, NO_LEVELLING, trackDb } from './loudness'

const on = { ...NO_LEVELLING, on: true }
const track = { codec: 'flac', gain: -6, peak: 0.5, album_gain: -4, album_peak: 0.9, album_rating_key: 200 }

it('plays each track at the reference level, plus the preamp', () => {
  expect(trackDb(track, NO_LEVELLING, false, true)).toBe(0) // (off: as it is)
  expect(trackDb(track, on, false, true)).toBe(-6)
  expect(trackDb(track, { ...on, preamp: 4 }, false, true)).toBe(-2)
  expect(trackDb({ ...track, gain: null }, on, false, true)).toBe(0) // (not analysed)
})

it('keeps an album’s levels when its tracks play together', () => {
  const items = [track, { ...track, album_rating_key: 200 }, { ...track, album_rating_key: 300 }]
  expect(asAlbum(items, 0)).toBe(true)
  expect(asAlbum(items, 2)).toBe(false)
  expect(trackDb(track, on, true, true)).toBe(-4)
})

it('never turns a track up past its peak without the limiter, and leaves the headroom', () => {
  // A quiet track (+9 dB to the reference), its peak at half scale (6 dB of room).
  const quiet = { ...track, gain: 9 }
  expect(trackDb(quiet, on, false, true)).toBe(9) // (the limiter catches it)
  expect(trackDb(quiet, { ...on, limiter: false }, false, false)).toBeCloseTo(6.02, 1)
  expect(trackDb(quiet, { ...on, limiter: false, headroom: 2 }, false, false)).toBeCloseTo(4.02, 1)
  expect(trackDb(track, { ...on, limiter: false, headroom: 2 }, false, false)).toBe(-8)
})

it('turns DSD up by its own gain, levelled or not', () => {
  const dsd = { ...track, codec: 'dsd_lsbf_planar', gain: null, peak: null }
  expect(trackDb(dsd, { ...NO_LEVELLING, dsd: 6 }, false, true)).toBe(6)
  expect(gainOf(-6.0206)).toBeCloseTo(0.5, 3)
})
