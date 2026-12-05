import type { QueueItem } from '../api/player'

/**
 * Loudness levelling (as Plexamp has it): each track played at the same loudness, from Plex's
 * analysis (its gain to ReplayGain's reference, -18 LUFS), with a preamp on top; an album's
 * tracks played together keep the album's gain, so its quiet songs stay quiet. A limiter at
 * the end keeps a track that's turned up from clipping; without it, a track is never turned
 * up past its peak, and the headroom turns everything down a little more. DSD files (quiet
 * once they're PCM) get a gain of their own, levelled or not.
 */

export type Levelling = { on: boolean; preamp: number; limiter: boolean; dsd: number; headroom: number; downmix: boolean }
export const NO_LEVELLING: Levelling = { on: false, preamp: 0, limiter: true, dsd: 0, headroom: 0, downmix: false }

type Gains = Pick<QueueItem, 'codec' | 'gain' | 'peak' | 'album_gain' | 'album_peak' | 'album_rating_key'>

/** Whether a track plays as part of its album: the one before or after it is from the same. */
export function asAlbum(items: Gains[], index: number): boolean {
  const album = items[index]?.album_rating_key
  return album != null && (items[index - 1]?.album_rating_key === album || items[index + 1]?.album_rating_key === album)
}

/** The gain a track is played at, dB. `limited`: a limiter catches what goes over (else it's
 * never turned up past its peak). */
export function trackDb(item: Gains, levelling: Levelling, album: boolean, limited: boolean): number {
  let db = 0
  const gain = album ? (item.album_gain ?? item.gain) : item.gain
  if (levelling.on && gain != null) {
    db += gain + levelling.preamp
    if (!levelling.limiter) db -= levelling.headroom
  }
  if ((item.codec ?? '').toLowerCase().startsWith('dsd')) db += levelling.dsd
  const peak = album ? (item.album_peak ?? item.peak) : item.peak
  if (!limited && peak && peak > 0)
    db = Math.min(db, -20 * Math.log10(peak) - (levelling.on && !levelling.limiter ? levelling.headroom : 0))
  return db
}

export const gainOf = (db: number) => 10 ** (db / 20)
