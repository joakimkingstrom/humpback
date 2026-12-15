import type { QueueItem } from '../api/player'

/**
 * Fades between songs (phase 4). Sweet fades use each song's loudness ramps: how its intro
 * rises and its ending falls, in dB against the song's own loudness, at seconds from its start
 * (or back from its end). Humpback measures them from the file (with the levels: see
 * humpback.levels); Plex gave its own. The fade overlaps the outgoing song's quiet ending with
 * the incoming song's quiet intro, so the music hardly dips and nothing loud is cut off; at most
 * the length set. Without ramps it's a short plain crossfade (PLAIN_S). Songs that follow each
 * other on an album are left gapless (no fade).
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
type Ramped = Pick<QueueItem, 'start_ramp' | 'end_ramp'>

type Ramp = number[][]

/** Quieter than this against the song's loudness counts as its quiet intro or ending, unless
 * set (Settings → Play). Lower: less of each counts as quiet, so the next song comes in later
 * and its intro plays less under the end of the one before. */
export const QUIET_DB = -12
/** A skip's fade: the old song out over this long, unless set. */
const SKIP_OUT_S = 3
/** A fade between songs whose ramps aren't known: a short plain crossfade (a long one plays the
 * two over each other, loud parts and all). */
export const PLAIN_S = 3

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
  if (tail === null) {
    const plain = Math.min(most, PLAIN_S) // (a plain crossfade)
    return { start: plain, out: plain, in: plain }
  }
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

const db = (gain: number) => (gain > 0 ? 20 * Math.log10(gain) : -Infinity)

/** How long into a fade the incoming song is the louder of the two (seconds), so what's shown
 * changes then: by the two fades' levels, and the songs' own at that point (their ramps,
 * when known). At the latest when the outgoing one has faded out. */
export function handoverAfter(plan: FadePlan, from: Ramped, to: Ramped): number {
  for (let t = 0; t < plan.out; t += 0.05) {
    const outgoing = db(fadeOut(t / plan.out)) + rampAt(from.end_ramp, plan.start - t)
    const incoming = db(fadeIn(plan.in > 0 ? t / plan.in : 1)) + rampAt(to.start_ramp, t)
    if (incoming >= outgoing) return Math.round(t * 100) / 100
  }
  return plan.out
}

/** Equal-power curves (the sum sounds even): a fade's level at progress p (0 to 1). */
export const fadeOut = (p: number) => Math.cos((Math.min(1, Math.max(0, p)) * Math.PI) / 2)
export const fadeIn = (p: number) => Math.sin((Math.min(1, Math.max(0, p)) * Math.PI) / 2)
