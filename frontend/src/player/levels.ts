/**
 * The progress curve (as Plexamp draws it): a song's loudness along it, from Plex's analysis,
 * shaped for drawing. Plex gives one level per point (dB); now playing draws the curve mirrored
 * above and below the line, the bar's rises from its top edge; loud parts tall, quiet ones
 * low, the quietest still a sliver.
 */

/** How far below the song's loudest a level still shows (dB). */
export const RANGE_DB = 30

/** Each point's height, 0 to 1: its loudness against the song's loudest, a sliver at least. */
export function heights(levels: number[]): number[] {
  if (!levels.length) return []
  const loudest = Math.max(...levels)
  return levels.map((v) => {
    const h = (v - (loudest - RANGE_DB)) / RANGE_DB
    return Math.max(0.06, Math.min(1, h)) ** 1.4 // (a little more shape to the loud parts)
  })
}

/** The mirrored outline (an SVG path) for heights, in a box `width` wide and 2 tall (the line
 * at 1): along the top, then back along the bottom. */
export function outline(h: number[], width = h.length): string {
  if (!h.length) return ''
  const step = width / Math.max(1, h.length - 1)
  const x = (i: number) => (i * step).toFixed(2)
  const top = h.map((v, i) => `${i ? 'L' : 'M'}${x(i)} ${(1 - v).toFixed(3)}`)
  const bottom = h.map((_, k) => h.length - 1 - k).map((i) => `L${x(i)} ${(1 + h[i]).toFixed(3)}`)
  return `${top.join('')}${bottom.join('')}Z`
}

/** The curve one way only (the bar's, rising from its top edge): an SVG path for heights in
 * a box `width` wide and 1 tall, the line along the bottom. */
export function rise(h: number[], width = h.length): string {
  if (!h.length) return ''
  const step = width / Math.max(1, h.length - 1)
  const top = h.map((v, i) => `L${(i * step).toFixed(2)} ${(1 - v).toFixed(3)}`)
  return `M0 1${top.join('')}L${width} 1Z`
}
