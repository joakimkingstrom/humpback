import type { QueueItem } from '../api/player'

/** "FLAC 16/44.1", "MP3 320": what the file is. */
export function formatLabel(item: QueueItem): string | null {
  if (!item.codec) return null
  const codec = item.codec.toUpperCase()
  const lossless = ['FLAC', 'ALAC', 'PCM', 'WAV', 'AIFF'].includes(codec)
  if (lossless && item.bit_depth && item.sampling_rate) {
    const khz = item.sampling_rate / 1000
    return `${codec} ${item.bit_depth}/${Number.isInteger(khz) ? khz : khz.toFixed(1)}`
  }
  return item.bitrate ? `${codec} ${item.bitrate}` : codec
}
