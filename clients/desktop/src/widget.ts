import type { Command, NowPlaying, UpNext } from './bridge'
import { rateCommand, scaleOf, type Scale } from './ratings'

/**
 * The Mac widget (macos-widget/): the app writes what's playing into a folder the two share
 * (macOS gives it to the app through native/widgets.node), and asks macOS to draw the widget
 * again. The widget's buttons each write what they ask into the folder's `requests/`, then
 * signal the app to look. The names here are the widget's too (macos-widget/Sources/Shared.swift).
 */
export const WIDGET_GROUP = 'NMZYQ23YQ8.com.humpback.desktop'
/** The signal that a button asked for something (in `requests/`). */
export const WIDGET_REQUEST = 'com.humpback.desktop.widget.request'
/** What the widget reads. */
export const WIDGET_STATE = 'now-playing.json'
/** Where the widget's requests wait, a file each. */
export const WIDGET_REQUESTS = 'requests'
/** The covers drawn no wider than this: the large widget's width, at 2×; Up next's, 28 points
 * at 2×. */
export const COVER_WIDTH = 728
export const UP_NEXT_WIDTH = 64
/** A request older than this is let go (asked while the app wasn't there to hear it). */
export const REQUEST_STALE = 30_000

/** What the widget reads (`now-playing.json`). With nothing playing there's no file. */
export type WidgetState = {
  key: string
  title: string
  artist: string | null
  album: string | null
  playing: boolean
  /** 0 to 10 (half stars), or null. */
  rating: number | null
  /** How the person rates, and what a like is kept as. */
  scale: Scale['scale']
  like: number
  /** The cover's file in the folder, if there is one. */
  cover: string | null
  /** Where in the track: `position` seconds at `at` (ms since 1970), of `duration` (null: an
   * older Play didn't say). */
  time: { position: number; duration: number; at: number } | null
  /** The DJ (null: an older Play didn't say; the widget leaves the DJ out). */
  dj: { on: string | null; last: string | null; station: boolean } | null
  can: { previous: boolean; next: boolean }
  /** The next tracks, each cover a file in the folder (or null). */
  upNext: UpNext[]
}

/** The file for Up next's cover at `i`. */
export const upNextFile = (i: number) => `next-${i}.jpg`

/** `covers`: the files written for the cover and Up next's (null where there's none). */
export function widgetState(now: NowPlaying, covers: { cover: string | null; upNext: (string | null)[] }): WidgetState {
  const { scale, like } = scaleOf(now)
  return {
    key: now.key,
    title: now.title,
    artist: now.artist,
    album: now.album,
    playing: now.playing,
    rating: now.rating,
    scale,
    like,
    cover: covers.cover,
    time: now.time ?? null,
    dj: now.dj ?? null,
    can: now.can ?? { previous: true, next: true },
    upNext: (now.upNext ?? []).map((x, i) => ({ ...x, cover: covers.upNext[i] ?? null })),
  }
}

/** A cover's address, for the widget's size: the server makes it as big as it's asked. */
export function widgetCoverUrl(cover: string, width = COVER_WIDTH): string {
  try {
    const url = new URL(cover)
    if (url.searchParams.has('size')) url.searchParams.set('size', String(width))
    return url.href
  } catch {
    return cover
  }
}

/** What a button asked for (a file in `requests/`), as a command for Play; null for anything
 * else, or one asked too long ago. */
export function commandFromRequest(sent: unknown, now = Date.now()): Command | null {
  if (!sent || typeof sent !== 'object') return null
  const s = sent as Record<string, unknown>
  if (typeof s.at !== 'number' || now - s.at > REQUEST_STALE) return null
  switch (s.do) {
    case 'play-pause':
    case 'next':
    case 'previous':
    case 'moar':
    case 'now-playing':
      return { kind: s.do }
    case 'rate':
      return typeof s.rating === 'number' && Number.isInteger(s.rating) && s.rating >= 1 && s.rating <= 10 ? rateCommand(s.rating) : null
    case 'dj':
      return s.dj === null || (typeof s.dj === 'string' && /^[a-z-]{1,30}$/.test(s.dj)) ? { kind: 'dj', dj: s.dj } : null
    case 'play-item':
      return typeof s.id === 'number' && Number.isInteger(s.id) && s.id > 0 ? { kind: 'play-item', id: s.id } : null
    default:
      return null
  }
}

/** A `humpback://` link (the widget's cover, names, and "Open Humpback"): what to do once the
 * window's showing. */
export function linkCommand(link: string): Command | null {
  try {
    const url = new URL(link)
    if (url.protocol !== 'humpback:') return null
    return url.hostname === 'now-playing' ? { kind: 'now-playing' } : null
  } catch {
    return null
  }
}
