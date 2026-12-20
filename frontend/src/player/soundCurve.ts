import { heights } from './levels'

/**
 * The sound curve (beta): the progress curve drawn as bars that also say how the track sounds
 * along it, from Humpback's own analysis. A bar's height is the loudness there, as the
 * plain curve's is; how much of its slot it fills is how heavy that stretch is (thin lines
 * for soft, a wall for heavy); its colour is how energetic (green for calm, through amber, to
 * red). Each dial comes as a digit, 0 to 9, for every ten seconds of the track.
 */

export type SoundCurves = { heavy?: string; energy?: string }
export type SoundBar = { x: number; width: number; height: number; fill: string | null }

/** How many bars across the curve, and the box they're drawn in (1000 wide). */
export const BARS = 150
const WIDTH = 1000
/** How much of its slot a bar fills: from the softest to the heaviest; and with no heaviness. */
const THINNEST = 0.22
const WIDEST = 0.92
const PLAIN = 0.7

const STOPS = [
  [76, 187, 108],
  [242, 173, 69],
  [229, 72, 47],
]

/** A dial's colour: 0 green (the calmest), through amber, to 1 red (the most energetic). */
export function dialColour(t: number): string {
  const x = Math.max(0, Math.min(1, t)) * 2
  const i = x >= 1 ? 1 : 0
  const mix = STOPS[i].map((v, k) => Math.round(v + (STOPS[i + 1][k] - v) * (x - i)))
  return `rgb(${mix.join(',')})`
}

/** A dial's value, 0 to 1, at this share of the way through the track; null with no curve. */
function at(curve: string | undefined, share: number): number | null {
  if (!curve) return null
  const digit = Number(curve[Math.min(curve.length - 1, Math.floor(share * curve.length))])
  return Number.isFinite(digit) ? digit / 9 : null
}

/** The bars for a track's loudness levels and its dials' curves; none without levels, or
 * when the track has no curve of either dial. */
export function soundBars(levels: number[], curves: SoundCurves | undefined, count = BARS): SoundBar[] {
  if (!levels.length || !curves || (!curves.heavy && !curves.energy)) return []
  const h = heights(levels)
  const slot = WIDTH / count
  return Array.from({ length: count }, (_, i) => {
    // The loudest point within the bar's stretch.
    const from = Math.floor((i / count) * h.length)
    const to = Math.max(from + 1, Math.floor(((i + 1) / count) * h.length))
    const height = Math.max(...h.slice(from, to))
    const share = (i + 0.5) / count
    const heavy = at(curves.heavy, share)
    const energy = at(curves.energy, share)
    const width = slot * (heavy === null ? PLAIN : THINNEST + (WIDEST - THINNEST) * heavy)
    return { x: (i + 0.5) * slot - width / 2, width, height, fill: energy === null ? null : dialColour(energy) }
  })
}

/** How many colours along the play bar's line, and how far either side of each its energy is
 * taken from (a share of the track), so it fades from one to the next. */
const LINE_STOPS = 50
const LINE_SPREAD = 0.03

/** The play bar's line in the sound curve's colours: its energy's colour along the track,
 * smoothed, as a gradient's stops (offset 0 to 1); none without an energy curve. */
export function lineStops(curves: SoundCurves | undefined, count = LINE_STOPS): { offset: number; colour: string }[] {
  const energy = curves?.energy
  if (!energy) return []
  return Array.from({ length: count }, (_, i) => {
    const offset = i / (count - 1)
    const near = [-1, -0.5, 0, 0.5, 1]
      .map((k) => at(energy, Math.max(0, Math.min(0.9999, offset + k * LINE_SPREAD))))
      .filter((v): v is number => v !== null)
    return { offset, colour: dialColour(near.length ? near.reduce((a, b) => a + b, 0) / near.length : 0) }
  })
}
