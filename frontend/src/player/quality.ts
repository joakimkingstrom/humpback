import type { QueueItem } from '../api/player'

/**
 * Quality: how a track is sent, as the person chose it (one choice for Wi-Fi and wired, one for
 * mobile data), and what the file needs converting to for it, if anything. Humpback converts
 * it (ffmpeg, cached): the player only asks for the target in the stream's address.
 */

export type Quality = 'original' | 'cd' | '320' | '256' | '192' | '128' | '96'
export type Target = 'flac' | 'hd88' | 'cd44' | 'cd48' | 'aac320' | 'aac256' | 'aac192' | 'aac128' | 'aac96'

export const QUALITIES: { value: Quality; label: string }[] = [
  { value: 'original', label: 'Original' },
  { value: 'cd', label: 'CD quality (FLAC, 16-bit)' },
  { value: '320', label: '320 kbps' },
  { value: '256', label: '256 kbps' },
  { value: '192', label: '192 kbps' },
  { value: '128', label: '128 kbps' },
  { value: '96', label: '96 kbps' },
]

/** The qualities up to one (an admin's cap). */
export const qualitiesTo = (cap: Quality) => QUALITIES.slice(QUALITIES.findIndex((q) => q.value === cap))

const LOSSLESS = ['flac', 'alac', 'pcm', 'wav', 'aiff', 'ape', 'wavpack', 'tta']
export const isLossless = (codec: string) => LOSSLESS.includes(codec) || codec.startsWith('dsd') || codec.startsWith('pcm')

let chosen: { home: Quality; mobile: Quality } = { home: 'original', mobile: 'original' }

export function setQuality(next: { home: Quality; mobile: Quality }) {
  chosen = next
}

/** Whether the browser says it's on mobile data (only some do: Chrome on Android). */
function onMobileData(): boolean {
  const connection = (navigator as Navigator & { connection?: { type?: string } }).connection
  return connection?.type === 'cellular'
}

/** The quality in use now (mobile data's where the browser says it's on it). */
function currentQuality(): Quality {
  return onMobileData() ? chosen.mobile : chosen.home
}

/** What a track needs converting to (null: the file as it is), for a quality and whether the
 * browser plays its format. */
export function targetFor(item: QueueItem, plays: boolean, quality: Quality = currentQuality()): Target | null {
  const codec = (item.codec ?? '').toLowerCase()
  const lossless = isLossless(codec)
  const dsd = codec.startsWith('dsd')
  // Hi-res: more than CD's 16 bits, or a rate above 48 kHz.
  const hires = dsd || (item.bit_depth ?? 16) > 16 || (item.sampling_rate ?? 44100) > 48000
  const cd = (): Target => ((item.sampling_rate ?? 44100) % 44100 === 0 || dsd ? 'cd44' : 'cd48')
  if (quality === 'original') {
    if (plays) return null
    return dsd ? 'hd88' : lossless ? 'flac' : 'aac320'
  }
  if (quality === 'cd') {
    if (lossless) return hires ? cd() : plays ? null : 'flac'
    return plays ? null : 'aac320'
  }
  const kbps = Number(quality)
  // A lossy file already within it stays as it is (give or take an encoder's rounding).
  if (!lossless && plays && item.bitrate && item.bitrate <= kbps * 1.1) return null
  return `aac${kbps}` as Target
}

/** A target in words, for the signal path. */
export function describeTarget(target: Target): string {
  if (target === 'flac') return 'FLAC, lossless'
  if (target === 'hd88') return 'FLAC 24-bit · 88.2 kHz'
  if (target === 'cd44') return 'FLAC 16-bit · 44.1 kHz (CD quality)'
  if (target === 'cd48') return 'FLAC 16-bit · 48 kHz (CD quality)'
  return `AAC ${target.slice(3)} kbps`
}
