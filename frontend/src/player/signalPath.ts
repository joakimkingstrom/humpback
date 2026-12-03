import type { QueueItem } from '../api/player'
import { describeTarget, type Target } from './quality'

/**
 * The signal path (as in the Play mockup): what happens to the music on its way from the file to
 * the speakers. The source (the file), Plex and Plekstender (played as it is, or converted for
 * the person's quality or the browser), the browser (decoding, resampling to the output's rate,
 * the volume) and the output.
 */

export type Step = { name: 'Source' | 'Plex' | 'Browser' | 'Output'; text: string; changed: boolean }
export type Output = { sampleRate: number | null; channels: number | null; volume: number; muted: boolean }

const LOSSLESS = ['flac', 'alac', 'pcm', 'wav', 'aiff', 'ape', 'wavpack', 'dsd']
const khz = (hz: number) => {
  const k = hz / 1000
  return `${Number.isInteger(k) ? k : k.toFixed(1)} kHz`
}

function isLossless(item: QueueItem): boolean {
  return LOSSLESS.includes((item.codec ?? '').toLowerCase())
}

/** The rate the browser gets: the file's, or what it was converted to. */
function rateSent(item: QueueItem, target: Target | null): number | null {
  const rate = item.sampling_rate ?? null
  if (target === 'cd44') return 44100
  if (target === 'cd48') return 48000
  if (target === 'hd88') return 88200
  if (target?.startsWith('aac') && rate && rate > 48000) return rate % 44100 === 0 ? 44100 : 48000
  return rate
}

export function signalPath(item: QueueItem, out: Output, target: Target | null = null): Step[] {
  const lossless = isLossless(item)
  const sent = rateSent(item, target)
  const source = [
    (item.codec ?? 'Unknown').toUpperCase(),
    item.bit_depth ? `${item.bit_depth}-bit` : null,
    item.sampling_rate ? khz(item.sampling_rate) : null,
    item.bitrate ? `${item.bitrate} kbps` : null,
  ]
    .filter(Boolean)
    .join(' · ')
  const resampled = Boolean(out.sampleRate && sent && out.sampleRate !== sent)
  const quieter = out.muted || out.volume < 1
  const browser = [
    resampled ? `Decoded and resampled to ${khz(out.sampleRate!)} (the output's rate)` : `Decoded${sent ? ` at ${khz(sent)}` : ''}, as it is`,
    out.muted ? 'muted' : quieter ? `the volume at ${Math.round(out.volume * 100)} % (lowered digitally)` : null,
  ]
    .filter(Boolean)
    .join('; ')
  const output = ['The system’s output', out.channels === 2 ? 'stereo' : out.channels ? `${out.channels} channels` : null, out.sampleRate ? khz(out.sampleRate) : null]
    .filter(Boolean)
    .join(' · ')
  return [
    { name: 'Source', text: `${source}${lossless ? ' (lossless)' : ' (lossy)'}`, changed: false },
    target
      ? { name: 'Plex', text: `Converted by Plekstender to ${describeTarget(target)}`, changed: true }
      : { name: 'Plex', text: 'Direct play: the file as it is, through Plekstender', changed: false },
    { name: 'Browser', text: browser, changed: resampled || quieter },
    { name: 'Output', text: output, changed: false },
  ]
}

/** One line on the whole path. */
export function summary(item: QueueItem, out: Output, target: Target | null = null, plays = true): string {
  if (target) return `Converted to ${describeTarget(target)}${plays ? ', for your quality' : `: this browser can’t play ${(item.codec ?? 'the file').toUpperCase()}`}`
  const steps = signalPath(item, out)
  const changed = steps.some((s) => s.changed)
  if (!isLossless(item)) return changed ? 'A lossy file, changed a little on the way' : 'A lossy file, played as it is'
  if (!changed) return out.sampleRate ? 'Bit-perfect: lossless all the way' : 'Lossless all the way'
  const why = [
    out.sampleRate && item.sampling_rate && out.sampleRate !== item.sampling_rate ? 'resampled' : null,
    out.muted || out.volume < 1 ? 'the volume' : null,
  ].filter(Boolean)
  return `Lossless, but not bit-perfect (${why.join(' and ')})`
}
