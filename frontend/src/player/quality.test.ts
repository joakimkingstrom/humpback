import { expect, it } from 'vitest'
import type { QueueItem } from '../api/player'
import { targetFor } from './quality'

const item = (over: Partial<QueueItem>) => ({ item_id: 1, rating_key: 1, title: 'A track', ...over }) as QueueItem
const cdFlac = item({ codec: 'flac', bit_depth: 16, sampling_rate: 44100, bitrate: 900 })
const hires = item({ codec: 'flac', bit_depth: 24, sampling_rate: 96000, bitrate: 3000 })
const hires88 = item({ codec: 'flac', bit_depth: 24, sampling_rate: 88200, bitrate: 2800 })
const mp3 = item({ codec: 'mp3', sampling_rate: 44100, bitrate: 320 })
const dsd = item({ codec: 'dsd_lsbf_planar', sampling_rate: 2822400 })

it('leaves a file as it is when it already fits', () => {
  expect(targetFor(cdFlac, true, 'original')).toBeNull()
  expect(targetFor(hires, true, 'original')).toBeNull()
  expect(targetFor(cdFlac, true, 'cd')).toBeNull()
  expect(targetFor(mp3, true, 'cd')).toBeNull()
  expect(targetFor(mp3, true, '320')).toBeNull()
})

it('converts what is above the quality chosen', () => {
  expect(targetFor(hires, true, 'cd')).toBe('cd48')
  expect(targetFor(hires88, true, 'cd')).toBe('cd44')
  expect(targetFor(cdFlac, true, '256')).toBe('aac256')
  expect(targetFor(mp3, true, '128')).toBe('aac128')
})

it('converts what the browser can’t play, losslessly where it can', () => {
  expect(targetFor(item({ codec: 'alac', bit_depth: 16, sampling_rate: 44100 }), false, 'original')).toBe('flac')
  expect(targetFor(dsd, false, 'original')).toBe('hd88')
  expect(targetFor(dsd, false, 'cd')).toBe('cd44')
  expect(targetFor(item({ codec: 'wmav2', bitrate: 192 }), false, 'original')).toBe('aac320')
  expect(targetFor(item({ codec: 'wmav2', bitrate: 192 }), false, '192')).toBe('aac192')
})
