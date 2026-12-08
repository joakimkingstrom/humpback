import { heights } from './levels'

/**
 * The sound curve (beta): the progress curve drawn as bars that also say how the track sounds
 * along it, from Plekstender's own analysis. A bar's height is the loudness there, as the
 * plain curve's is; how much of its slot it fills is how heavy that stretch is (thin lines
 * for soft, a wall for heavy); its colour is how energetic (blue for calm, through amber, to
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
  [74, 156, 240],
  [242, 173, 69],
  [229, 72, 47],
]

/** A dial's colour: 0 blue (the calmest), through amber, to 1 red (the most energetic). */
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
