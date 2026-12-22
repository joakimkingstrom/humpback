import type { Command, NowPlaying } from './bridge'

/**
 * The Mac widget (macos-widget/): the app writes what's playing into a folder the two share, and
 * asks macOS to draw the widget again (native/widgets.node). The widget's buttons write what they
 * ask into the same folder and signal the app to look. The names here are the widget's too
 * (macos-widget/Sources).
 */
export const WIDGET_GROUP = 'NMZYQ23YQ8.com.humpback.desktop'
/** The signal that a button asked for something (in `request.json`). */
export const WIDGET_REQUEST = 'com.humpback.desktop.widget.request'
/** The covers drawn no wider than this: the large widget's width, at 2×. */
export const COVER_WIDTH = 728

/** What the widget reads (`now-playing.json`). */
export type WidgetState = {
  key: string
  title: string
  artist: string | null
  album: string | null
  playing: boolean
  rating: number | null
  /** The cover's file in the folder, if there is one. */
  cover: string | null
}

export function widgetState(now: NowPlaying, cover: string | null): WidgetState {
  return { key: now.key, title: now.title, artist: now.artist, album: now.album, playing: now.playing, rating: now.rating, cover }
}

/** What a button asked for (the widget's `request.json`), as a command for Play; null for
 * anything else. */
export function commandFromRequest(sent: unknown): Command | null {
  if (!sent || typeof sent !== 'object') return null
  const what = (sent as Record<string, unknown>).do
  if (what === 'play-pause' || what === 'next' || what === 'previous' || what === 'moar') return { kind: what }
  const stars = typeof what === 'string' ? /^rate-([1-5])$/.exec(what) : null
  if (stars) return { kind: 'rate', stars: Number(stars[1]) as 1 | 2 | 3 | 4 | 5 }
  return null
}
