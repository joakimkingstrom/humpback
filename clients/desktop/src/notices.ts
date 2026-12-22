import type { NowPlaying } from './bridge'
import { liked, ratingWords, starsFor, type Scale } from './ratings'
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

/** A shortcut rated the track playing (`rating`, 1 to 10, as the person rates). Always said,
 * whatever the other notifications are set to: the keys rate it even when they were pressed for
 * another app. With the rating it had before. */
export function ratedNotice(now: NowPlaying, rating: number, scale: Scale): Notice {
  const before = ratingWords(now.rating, scale)
  const thumbs = scale.scale === 'thumbs'
  const same = thumbs ? Boolean(now.rating) && liked(now.rating ?? 0) === liked(rating) : now.rating === rating
  const was = same ? `Already ${before}` : before ? `Was ${before}` : 'No rating before'
  const track = [now.artist, now.title].filter(Boolean).join(' · ')
  const title = thumbs ? (liked(rating) ? 'Liked' : 'Disliked') : `Rated ${starsFor(rating)}`
  return { kind: 'rated', title, body: `${track}\n${was}`, cover: now.cover }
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
  const out: NowPlaying = {
    key,
    title,
    artist: text(s.artist),
    album: text(s.album),
    cover: text(s.cover, 2000),
    playing: s.playing === true,
    rating,
  }
  // (6) How the person rates.
  if (s.scale === 'half' || s.scale === 'whole' || s.scale === 'thumbs') {
    out.scale = s.scale
    out.like = s.like === 8 || s.like === 10 ? s.like : 6
  }
  // (7) For the Mac widget.
  const number = (v: unknown, min = 0) => (typeof v === 'number' && Number.isFinite(v) && v >= min ? v : null)
  const time = s.time as Record<string, unknown> | null | undefined
  if (time && typeof time === 'object') {
    const [position, duration, at] = [number(time.position), number(time.duration), number(time.at)]
    if (position !== null && duration !== null && at !== null) out.time = { position, duration, at }
  }
  const dj = s.dj as Record<string, unknown> | null | undefined
  if (dj && typeof dj === 'object') out.dj = { on: text(dj.on, 50), last: text(dj.last, 50), station: dj.station === true }
  const can = s.can as Record<string, unknown> | null | undefined
  if (can && typeof can === 'object') out.can = { previous: can.previous !== false, next: can.next !== false }
  if (Array.isArray(s.upNext)) {
    out.upNext = s.upNext
      .slice(0, 10)
      .flatMap((x: unknown) => {
        const t = (x && typeof x === 'object' ? x : {}) as Record<string, unknown>
        const id = number(t.id, 1)
        const title = text(t.title)
        return id !== null && Number.isInteger(id) && title ? [{ id, title, artist: text(t.artist), cover: text(t.cover, 2000) }] : []
      })
      .slice(0, 3)
  }
  return out
}
