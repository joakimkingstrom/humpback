import { expect, it } from 'vitest'
import type { QueueItem } from '../api/player'
import { signalPath, summary } from './signalPath'

const flac = {
  item_id: 1, rating_key: 1, title: 'Song', artist: null, album: null, album_rating_key: null, artist_rating_key: null,
  duration_ms: 1000, thumb: null, codec: 'flac', container: 'flac', bitrate: 912, sampling_rate: 44100, bit_depth: 16,
  loudness: null, gain: null, peak: null, start_ramp: [], end_ramp: [],
} as QueueItem
const out = { sampleRate: 44100, channels: 2, volume: 1, muted: false }

it('follows the music from the file to the speakers', () => {
  expect(signalPath(flac, out).map((s) => [s.name, s.text, s.changed])).toEqual([
    ['Source', 'FLAC · 16-bit · 44.1 kHz · 912 kbps (lossless)', false],
    ['Plex', 'Direct play: the file as it is, through Plekstender', false],
    ['Browser', 'Decoded at 44.1 kHz, as it is', false],
    ['Output', 'The system’s output · stereo · 44.1 kHz', false],
  ])
  expect(summary(flac, out)).toBe('Bit-perfect: lossless all the way')
})

it('says where it changes on the way: resampled, or the volume', () => {
  const at48 = { ...out, sampleRate: 48000 }
  const browser = signalPath(flac, at48)[2]
  expect(browser).toEqual({ name: 'Browser', text: "Decoded and resampled to 48 kHz (the output's rate)", changed: true })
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
