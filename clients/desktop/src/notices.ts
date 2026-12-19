import type { NowPlaying } from './bridge'
import type { Settings } from './settings'

/** A notification to show: a track starting (with its cover), the music paused, or a shortcut's
 * rating. */
export type Notice = { kind: 'track' | 'paused' | 'rated'; title: string; body: string; cover: string | null }

/** What was playing, and the last track a notification was shown for. */
export type NoticeState = { now: NowPlaying | null; shown: string | null }
export const NO_NOTICES: NoticeState = { now: null, shown: null }

const byline = (n: NowPlaying) => [n.artist, n.album].filter(Boolean).join(' · ')

/**
 * What Play's latest word means for the notifications: a track starting is shown once, when it
 * starts playing (not when it's resumed after a pause); pausing is shown when the track that was
 * playing stops. Each as `on` allows.
 */
export function noticeStep(state: NoticeState, now: NowPlaying | null, on: Settings['notifications']): [NoticeState, Notice | null] {
  if (!now) return [{ now: null, shown: state.shown }, null]
  if (now.playing && now.key !== state.shown) {
    const notice: Notice | null = on.track ? { kind: 'track', title: now.title, body: byline(now), cover: now.cover } : null
    return [{ now, shown: now.key }, notice]
  }
  const paused = state.now?.playing === true && !now.playing && state.now.key === now.key
  const notice: Notice | null =
    paused && on.paused
      ? { kind: 'paused', title: 'Paused', body: [now.title, now.artist].filter(Boolean).join(' · '), cover: now.cover }
      : null
  return [{ now, shown: state.shown }, notice]
}

/** How long a notification stays, in the notification centre too: what's playing is soon old
 * news, and a rating keeps its Undo for a minute. */
export const CLEAR_AFTER: Record<Notice['kind'], number> = { track: 10_000, paused: 10_000, rated: 60_000 }

/** "★★★½" for a rating of 7 (0 to 10), or null for none. */
export function starsFor(rating: number | null): string | null {
  if (!rating) return null
  return '★'.repeat(Math.floor(rating / 2)) + (rating % 2 ? '½' : '')
}

/** A shortcut rated the track playing. Always said, whatever the other notifications are set to:
 * the keys rate it even when they were pressed for another app. With the rating it had before. */
export function ratedNotice(now: NowPlaying, stars: 1 | 2 | 3 | 4 | 5): Notice {
  const before = starsFor(now.rating)
  const was = now.rating === stars * 2 ? `Already ${before}` : before ? `Was ${before}` : 'No rating before'
  const track = [now.artist, now.title].filter(Boolean).join(' · ')
  return { kind: 'rated', title: `Rated ${'★'.repeat(stars)}`, body: `${track}\n${was}`, cover: now.cover }
}

/** The window's title and the tray's tooltip: "Title · Artist", or the app's name. */
export function titleFor(now: NowPlaying | null): string {
  if (!now) return 'Humpback'
  return [now.title, now.artist].filter(Boolean).join(' · ')
}

/** What Play sent, checked (it's from a web page): what's playing, or null for anything else. */
export function nowPlayingFrom(sent: unknown): NowPlaying | null {
  if (!sent || typeof sent !== 'object') return null
  const s = sent as Record<string, unknown>
  const text = (v: unknown, max = 500) => (typeof v === 'string' && v ? v.slice(0, max) : null)
  const key = text(s.key, 100)
  const title = text(s.title)
  if (!key || !title) return null
  const rating = typeof s.rating === 'number' && s.rating >= 0 && s.rating <= 10 ? s.rating : null
  return { key, title, artist: text(s.artist), album: text(s.album), cover: text(s.cover, 2000), playing: s.playing === true, rating }
}
