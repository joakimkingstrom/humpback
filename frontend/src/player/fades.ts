import type { QueueItem } from '../api/player'

/**
 * Fades between songs (phase 4). Sweet fades use the loudness ramps Plex has for each song (as
 * Plexamp asks for them): how its intro rises and its ending falls, in dB against the song's
 * own loudness, at seconds from its start (or back from its end). The fade overlaps the
 * outgoing song's quiet ending with the incoming song's quiet intro, so the music hardly dips
 * and nothing loud is cut off; at most the length set. Without ramps it's a plain crossfade of
 * that length. Songs that follow each other on an album are left gapless (no fade).
 * Skipping fades too: the old song out over the skip fade's length, and the next one in as a
 * sweet fade brings it in.
 */

/** `onSkip`: a click on Next (Previous, a song in the queue) fades; `onHold`: a long press on
 * Next does; `skipSeconds`: how long those take. `quietEnd` and `quietStart`: how much quieter
 * than the song (dB) its ending and its intro must be to count as quiet (QUIET_DB unless set). */
export type FadeOptions = {
  on: boolean
  seconds: number
  onSkip: boolean
  onHold?: boolean
  skipSeconds?: number
  quietEnd?: number
  quietStart?: number
}
/** How Next was pressed. */
export type Press = 'click' | 'hold'
export type FadePlan = { start: number; out: number; in: number }

type Ramp = number[][]

/** Quieter than this against the song's loudness counts as its quiet intro or ending, unless
 * set (Settings → Play). Lower: less of each counts as quiet, so the next song comes in later
 * and its intro plays less under the end of the one before. */
export const QUIET_DB = -12
/** A skip's fade: the old song out over this long, unless set. */
const SKIP_OUT_S = 3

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
      if (!prev) return p[1]
      // Where the line between the two crosses it.
      const share = (quiet - prev[0]) / (p[0] - prev[0])
      return prev[1] + share * (p[1] - prev[1])
    }
    prev = p
  }
  return points[points.length - 1][1] // (quiet all along what's known)
}

/** Whether two songs follow each other on an album (played gapless, with no fade). */
export function gapless(a: QueueItem, b: QueueItem): boolean {
  return a.album_item_key != null && a.album_item_key === b.album_item_key
}

/** The fade from one song into the next: when it starts (seconds before the outgoing song
 * ends), and how long each fades (out, and in). None: no fade (off, or gapless). */
export function fadePlan(from: QueueItem, to: QueueItem, opts: FadeOptions): FadePlan | null {
  if (!opts.on || gapless(from, to)) return null
  const most = Math.max(1, opts.seconds)
  const tail = quietSpan(from.end_ramp, opts.quietEnd)
  if (tail === null) return { start: most, out: most, in: most } // a plain crossfade
  const intro = quietSpan(to.start_ramp, opts.quietStart) ?? 0
  const overlap = Math.min(most, Math.max(1, tail + intro))
  return { start: overlap, out: overlap, in: Math.min(overlap, Math.max(0.5, overlap - intro)) }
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

/** Equal-power curves (the sum sounds even): a fade's level at progress p (0 to 1). */
export const fadeOut = (p: number) => Math.cos((Math.min(1, Math.max(0, p)) * Math.PI) / 2)
export const fadeIn = (p: number) => Math.sin((Math.min(1, Math.max(0, p)) * Math.PI) / 2)
