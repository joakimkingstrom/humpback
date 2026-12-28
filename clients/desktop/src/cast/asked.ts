/**
 * What Play asks for, checked: it comes from the server's page.
 */
import type { CastTrack } from '../bridge'

const text = (v: unknown, most = 1000) => (typeof v === 'string' ? v.slice(0, most) : '')

function link(v: unknown): string | null {
  try {
    return typeof v === 'string' && /^https?:$/.test(new URL(v).protocol) ? v : null
  } catch {
    return null
  }
}

/** A receiver's app id, as Google gives them. */
export const isReceiver = (id: unknown): id is string => typeof id === 'string' && /^[0-9A-F]{8}$/.test(id)

/** A track to play (null: not one). */
export function trackAsked(sent: unknown): CastTrack | null {
  const t = (sent && typeof sent === 'object' ? sent : {}) as Record<string, unknown>
  const url = link(t.url)
  if (!url || typeof t.itemKey !== 'number') return null
  return {
    url,
    contentType: text(t.contentType, 100) || 'audio/mpeg',
    cover: link(t.cover),
    title: text(t.title),
    artist: text(t.artist),
    album: text(t.album),
    itemKey: t.itemKey,
  }
}

/** A place in the page (null: not one), on a page zoomed this much. */
export function placeAsked(sent: unknown, zoom: number) {
  const { x, y, width, height } = (sent && typeof sent === 'object' ? sent : {}) as Record<string, unknown>
  const all = [x, y, width, height].map((n) => (typeof n === 'number' && Number.isFinite(n) ? n * zoom : NaN))
  return all.some(Number.isNaN) ? null : { x: all[0], y: all[1], width: all[2], height: all[3] }
}

/** Seconds into a track. */
export const seconds = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? Math.max(0, v) : 0)

/** A volume, 0 to 1. */
export const level = (v: unknown) => Math.min(1, seconds(v))
