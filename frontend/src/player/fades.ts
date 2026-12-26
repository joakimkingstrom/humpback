import type { QueueItem } from '../api/player'

/**
 * Smooth fades between tracks. They use each track's loudness ramps: how its intro rises and
 * its ending falls, in dB against the track's own loudness, at seconds from its start (or back
 * from its end). Humpback measures them from the file (with the levels: see humpback.levels);
 * Plex gave its own. Neither track's volume changes: the next one starts during the outgoing
 * one's quiet ending, so its quiet intro fills that, and the outgoing one plays out to its end.
 * The gap between the music of the two is as small as it can be, and nothing's cut off. At most
 * the length set. A quiet ending longer than that (rain, a hum, minutes of it): the next track
 * starts where it begins, and it fades out over the length set. Without ramps the next starts as
 * the outgoing one ends. Tracks that follow each other on an album are left gapless.
 * Skipping fades: the old track out over the skip fade's length, and the next one in.
 * Talk at a track's edges, skipped (`skipTalk`): it starts where its music does and ends where
 * the talk begins (as the server heard them: `music_from`, `music_until`), and its fades go by
 * the music it has left. Not between tracks that follow each other on an album.
 */

/** `onSkip`: a click on Next (Previous, a song in the queue) fades; `onHold`: a long press on
 * Next does; `skipSeconds`: how long those take. `quietEnd` and `quietStart`: how much quieter
 * than the song (dB) its ending and its intro must be to count as quiet (QUIET_DB unless set).
 * `silentIntro`: the next track is silent until it takes over. */
export type FadeOptions = {
  on: boolean
  seconds: number
  onSkip: boolean
  onHold?: boolean
  skipSeconds?: number
  quietEnd?: number
  quietStart?: number
  /** The next track stays silent through the overlap until it takes over (when it's the
   * louder), then comes in as the one before goes out: one track heard at a time. */
  silentIntro?: boolean
  /** Talk at the start and end of tracks is skipped. */
  skipTalk?: boolean
}
/** How Next was pressed. */
export type Press = 'click' | 'hold'
/** `start`: when the next track starts, in seconds before the outgoing one ends. `cut`: a long
 * quiet ending fades out, from `after` seconds after the next track starts, over `seconds`. */
export type FadePlan = { start: number; cut?: { after: number; seconds: number } }
type Ramped = Pick<QueueItem, 'start_ramp' | 'end_ramp'>

type Ramp = number[][]

/** Quieter than this against the song's loudness counts as its quiet intro or ending, unless
 * set (Settings → Play). Lower: less of each counts as quiet, so the next song comes in later
 * and its intro plays less under the end of the one before. */
export const QUIET_DB = -20
/** A skip's fade: the old track out over this long, unless set. */
const SKIP_OUT_S = 3
/** Shorter overlaps than this aren't worth it: the next track starts as the outgoing one ends. */
const LEAST_S = 0.1

/** How long (seconds, from its edge) a ramp stays quiet: the intro before it rises past
 * `quiet` (dB), or the ending after it last falls below it (counted back from the end). Points
 * are (dB, seconds from the edge); between two points it's taken as a straight line. None: no
 * ramp. */
export function quietSpan(ramp: Ramp | null | undefined, quiet = QUIET_DB): number | null {
  const points = (ramp ?? []).filter((p) => p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1])).sort((a, b) => a[1] - b[1])
  if (!points.length) return null
  let prev: number[] | null = null
  for (const p of points) {
    if (p[0] >= quiet) {
      // Loud from its first point: no quiet part at all. (Humpback's points are each half
      // second's middle, so the first is at 0.25 s: taken as quiet, it put the next track
      // over a still-loud ending.)
      if (!prev) return 0
      // Where the line between the two crosses it.
      const share = (quiet - prev[0]) / (p[0] - prev[0])
      return prev[1] + share * (p[1] - prev[1])
    }
    prev = p
  }
  return points[points.length - 1][1] // (quiet all along what's known)
}

/** Whether two songs follow each other on an album (played gapless, with no fade). */
export function gapless(a: Pick<QueueItem, 'album_item_key'>, b: Pick<QueueItem, 'album_item_key'>): boolean {
  return a.album_item_key != null && a.album_item_key === b.album_item_key
}

type Talk = Pick<FadeOptions, 'skipTalk'>
type Edged = Pick<QueueItem, 'album_item_key' | 'music_from' | 'music_until'>

/** With talk skipped: where a track's music starts after a spoken intro (seconds; 0: at its
 * start). Not when it follows `before` on an album: the intro's the album's. */
export function musicFrom(item: Edged, before: Edged | null | undefined, opts: Talk): number {
  if (!opts.skipTalk || !item.music_from || (before && gapless(before, item))) return 0
  return item.music_from
}

/** With talk skipped: where talk at a track's end begins (seconds from its start; None: it
 * plays to its end). Not when `after` follows it on an album. */
export function musicUntil(item: Edged, after: Edged | null | undefined, opts: Talk): number | null {
  if (!opts.skipTalk || item.music_until == null || (after && gapless(item, after))) return null
  return item.music_until
}

/** Loud from the edge: no quiet part (what a cut edge has, its ramp being the talk's). */
const LOUD: Ramp = [[0, 0]]

/** A track as its fades take it with talk skipped: an edge that's cut is loud right up to the
 * cut (its ramp is the talk's, not the music's). */
export function talkTrimmed<T extends Edged & Ramped>(
  item: T,
  before: Edged | null | undefined,
  after: Edged | null | undefined,
  opts: Talk,
): T {
  const [start, end] = [musicFrom(item, before, opts) > 0, musicUntil(item, after, opts) !== null]
  if (!start && !end) return item
  return { ...item, ...(start && { start_ramp: LOUD }), ...(end && { end_ramp: LOUD }) }
}

/** When the next track starts, during the outgoing one's quiet ending: its own quiet ending and
 * the next one's quiet intro, so the music of the two meets with the least gap. A quiet ending
 * longer than the most the two may overlap: the next one starts where it begins (less its quiet
 * intro, as far as that may overlap), and the ending fades out over that most from where it
 * begins. None: the next starts as the outgoing one ends (off, gapless, no ramps, or no quiet to
 * overlap). */
export function fadePlan(from: QueueItem, to: QueueItem, opts: FadeOptions): FadePlan | null {
  if (!opts.on || gapless(from, to)) return null
  const tail = quietSpan(from.end_ramp, opts.quietEnd)
  if (tail === null) return null
  const intro = quietSpan(to.start_ramp, opts.quietStart) ?? 0
  const most = Math.max(1, opts.seconds)
  if (tail > most) {
    const under = Math.min(intro, most)
    return { start: tail + under, cut: { after: under, seconds: most } }
  }
  const start = Math.min(most, tail + intro)
  return start < LEAST_S ? null : { start }
}

/** A skip's fade (out, and in), by how Next was pressed, into `to` (when it's known). The next
 * song comes in as a sweet fade brings it in: over the fade, less its own quiet intro (it's
 * quiet already); without its ramp, a plain crossfade. None: it skips at once. */
export function skipFade(opts: FadeOptions, press: Press = 'click', to?: QueueItem | null): { out: number; in: number } | null {
  const fades = press === 'hold' ? (opts.onHold ?? true) : opts.onSkip
  if (!fades) return null
  const out = Math.max(1, Math.min(10, opts.skipSeconds ?? SKIP_OUT_S))
  const intro = quietSpan(to?.start_ramp, opts.quietStart) ?? 0
  return { out, in: Math.min(out, Math.max(0.5, out - intro)) }
}

/** A ramp's level (dB) at `s` seconds from its edge: straight lines between its points, the
 * song's own level (0) past them or without one. */
export function rampAt(ramp: Ramp | null | undefined, s: number): number {
  const points = (ramp ?? []).filter((p) => p.length >= 2).sort((a, b) => a[1] - b[1])
  if (!points.length || s > points[points.length - 1][1]) return 0
  if (s <= points[0][1]) return points[0][0]
  for (let k = 1; k < points.length; k++) {
    const [a, b] = [points[k - 1], points[k]]
    if (s <= b[1]) return a[0] + ((s - a[1]) / (b[1] - a[1] || 1)) * (b[0] - a[0])
  }
  return 0
}

/** How long after the next track starts it's the louder of the two (seconds), so what's shown
 * changes then: by the two tracks' ramps (both play at full volume). At the latest when the
 * outgoing one ends. */
export function handoverAfter(plan: FadePlan, from: Ramped, to: Ramped): number {
  for (let t = 0; t < plan.start; t += 0.05) {
    if (rampAt(to.start_ramp, t) >= rampAt(from.end_ramp, plan.start - t)) return Math.round(t * 100) / 100
  }
  return plan.start
}

/** Equal-power curves (the sum sounds even): a fade's level at progress p (0 to 1). */
export const fadeOut = (p: number) => Math.cos((Math.min(1, Math.max(0, p)) * Math.PI) / 2)
export const fadeIn = (p: number) => Math.sin((Math.min(1, Math.max(0, p)) * Math.PI) / 2)
