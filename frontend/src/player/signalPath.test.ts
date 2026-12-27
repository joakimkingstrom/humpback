import { expect, it } from 'vitest'
import type { QueueItem } from '../api/player'
import { grade, GRADE_PILL, signalPath, summary } from './signalPath'

const flac = {
  item_id: 1,
  item_key: 1,
  title: 'Song',
  artist: null,
  album: null,
  album_item_key: null,
  artist_item_key: null,
  duration_ms: 1000,
  thumb: null,
  codec: 'flac',
  container: 'flac',
  bitrate: 912,
  sampling_rate: 44100,
  bit_depth: 16,
  loudness: null,
  gain: null,
  peak: null,
  start_ramp: [],
  end_ramp: [],
  added_by: 'you',
  requested: false,
} as QueueItem
const out = { sampleRate: 44100, channels: 2, volume: 1, muted: false }

it('follows the music from the file to the speakers', () => {
  expect(signalPath(flac, out).map((s) => [s.name, s.text, s.changed])).toEqual([
    ['Source', 'FLAC · 16-bit · 44.1 kHz · 912 kbps (lossless)', false],
    ['Server', 'Direct play: the file as it is, through Humpback', false],
    ['Browser', 'Decoded at 44.1 kHz, as it is', false],
    ['Output', 'The system’s output · stereo · 44.1 kHz', false],
  ])
  expect(summary(flac, out)).toBe('Bit-perfect: lossless all the way')
})

it('says where it changes on the way: resampled, or the volume', () => {
  const at48 = { ...out, sampleRate: 48000 }
  const browser = signalPath(flac, at48)[2]
  expect(browser).toEqual({ name: 'Browser', text: 'Decoded and resampled to 48 kHz (the output’s rate)', changed: true, better: false })
  expect(summary(flac, at48)).toBe('Lossless, but not bit-perfect (resampled)')
  const quieter = { ...at48, volume: 0.8 }
  expect(signalPath(flac, quieter)[2].text).toContain('the volume at 80 % (lowered digitally)')
  expect(summary(flac, quieter)).toBe('Lossless, but not bit-perfect (resampled and the volume)')
  expect(signalPath({ ...flac, sampling_rate: 96000, bit_depth: 24 }, { ...out, sampleRate: 96000 })[0].text).toContain('24-bit · 96 kHz')
})

it('knows a lossy file', () => {
  const mp3 = { ...flac, codec: 'mp3', bitrate: 320, bit_depth: null }
  expect(signalPath(mp3, out)[0].text).toBe('MP3 · 44.1 kHz · 320 kbps (lossy)')
  expect(summary(mp3, out)).toBe('A lossy file, played as it is')
})

it('grades what reaches the speakers, for the pill’s colour', () => {
  const mp3 = { ...flac, codec: 'mp3', bitrate: 320, bit_depth: null }
  // Green: a lossless file as it is (the volume doesn’t count); FLAC made of it for a browser
  // that can’t play the file loses nothing.
  expect(grade(flac, out)).toBe('best')
  expect(grade(flac, { ...out, volume: 0.5 })).toBe('best')
  expect(grade({ ...flac, codec: 'alac' }, out, 'flac')).toBe('best')
  expect(grade(flac, { ...out, sampleRate: null })).toBe('best') // (the output’s rate isn’t known)
  // Blue, and only this: that, levelled.
  expect(grade(flac, out, null, true)).toBe('improved')
  // Yellow: lossless, but resampled, or converted to a lower lossless form (levelled or not).
  expect(grade(flac, { ...out, sampleRate: 48000 })).toBe('good')
  expect(grade(flac, { ...out, sampleRate: 48000 }, null, true)).toBe('good')
  expect(grade({ ...flac, sampling_rate: 96000, bit_depth: 24 }, out, 'cd44')).toBe('good')
  // Orange: a lossy file, or one converted to lossy.
  expect(grade(mp3, out)).toBe('fair')
  expect(grade(mp3, out, null, true)).toBe('fair')
  expect(grade(flac, out, 'aac256')).toBe('fair')
  expect(Object.values(GRADE_PILL).filter((c) => c.includes('improved'))).toEqual(['border-grade-improved/50 bg-grade-improved/15'])
})

it('says when a track is levelled', () => {
  const browser = signalPath(flac, out, null, -7.6)[2]
  expect(browser).toEqual({
    name: 'Browser',
    text: 'Decoded at 44.1 kHz, as it is; levelled to the same loudness as the rest (−7.6 dB)',
    changed: false,
    better: true,
  })
  expect(signalPath(flac, out, null, 2)[2].text).toContain('(+2.0 dB)')
  expect(summary(flac, out, null, true, -7.6)).toBe('Lossless all the way, and levelled to the same loudness as the rest')
  expect(summary(flac, { ...out, sampleRate: 48000 }, null, true, -7.6)).toBe('Lossless, but not bit-perfect (resampled)')
})

it('says when the equaliser is on', () => {
  const browser = signalPath(flac, out, null, null, true)[2]
  expect(browser).toEqual({ name: 'Browser', text: 'Decoded at 44.1 kHz, as it is; equalised', changed: false, better: true })
  expect(signalPath(flac, out, null, -7.6, true)[2].text).toBe(
    'Decoded at 44.1 kHz, as it is; levelled to the same loudness as the rest (−7.6 dB); equalised',
  )
  expect(summary(flac, out, null, true, null, true)).toBe('Lossless all the way, and equalised')
  expect(summary(flac, out, null, true, -7.6, true)).toBe('Lossless all the way, levelled to the same loudness as the rest, and equalised')
  expect(summary(flac, { ...out, sampleRate: 48000 }, null, true, null, true)).toBe('Lossless, but not bit-perfect (resampled)')
  expect(signalPath(flac, out)[2].text).not.toContain('equalised')
})
