/**
 * The now-playing bar's shape, between the bar and the mini player (as in the Play mockup).
 *
 * Only the shape changes, nothing fades: the bar narrows and shortens into its cover at the
 * bottom left, which grows to fill it (always square), while the bar's controls slide in behind
 * the cover with its right edge. The progress line along the bar's top edge becomes a ring round
 * the cover, starting at its top-left corner (just after the bend) and going clockwise: on the
 * way the line curls up (and uncurls on the way back), its start only moving a little.
 */

export type MiniSize = 's' | 'm' | 'l'
export const MINI_SIZES: Record<MiniSize, number> = { s: 64, m: 104, l: 160 }
export const BAR_HEIGHT = 76

/** The shape: the frame (left, bottom, width, height, corner), the cover in it, and how far
 * it is from the bar (0) to the mini player (1). */
export type Geometry = {
  x: number
  b: number
  w: number
  h: number
  r: number
  cx: number
  cy: number
  cs: number
  cr: number
  mini: number
}

export function geometry(mini: MiniSize | null, width: number): Geometry {
  if (mini) {
    const s = MINI_SIZES[mini]
    return { x: 16, b: 16, w: s, h: s, r: 12, cx: 0, cy: 0, cs: s, cr: 12, mini: 1 }
  }
  return { x: 0, b: 0, w: width, h: BAR_HEIGHT, r: 0, cx: 10, cy: 10, cs: 56, cr: 6, mini: 0 }
}

export function between(from: Geometry, to: Geometry, p: number): Geometry {
  const out = { ...to }
  for (const k of Object.keys(to) as (keyof Geometry)[]) out[k] = from[k] + (to[k] - from[k]) * p
  return out
}

/** The move's timing: how far along (0 to 1) at each millisecond. As tuned in the mockup:
 * no wall and no hold, a burst of speed at the start (1.7×) that fades, and an easy landing. */
const TUNE = { pace: 700, wallAt: 0, held: 0, give: 0, burst: 1.7, burstFade: 0.4 }

export function curve(t = TUNE): number[] {
  const out: number[] = []
  const rate = 1 / t.pace
  const tA = Math.max(1, Math.round(t.wallAt * t.pace * 1.5))
  if (t.wallAt > 0)
    for (let k = 0; k < tA; k++) {
      const u = k / tA
      out.push(t.wallAt * (u < 0.5 ? 2 * u * u : 1 - (-2 * u + 2) ** 2 / 2))
    }
  for (let k = 0; k < t.held; k++) out.push(t.wallAt + t.give * (k / t.held) ** 2)
  let pos = t.wallAt + (t.held ? t.give : 0)
  for (let k = 0; pos < 1 - 1e-4 && k < 6000; k++) {
    let v = rate * (1 + (t.burst - 1) * Math.exp(-k / Math.max(1, t.burstFade * t.pace)))
    const rem = 1 - pos
    if (rem < 0.22) v *= Math.max(0.05, Math.sqrt(rem / 0.22))
    pos = Math.min(1, pos + v)
    out.push(pos)
  }
  out.push(1)
  return out
}

// --- the progress line: straight along the top, or a ring round the cover ------------------

const STEPS = 260

/** A rounded square's outline, from its top-left corner (just after the bend), clockwise:
 * its length, and the point and heading at any distance along it. */
function ring(x0: number, y0: number, size: number, r: number) {
  const q = Math.PI / 2
  const st = size - 2 * r
  const ar = q * r
  const arc = (cx: number, cy: number, k: number) => (u: number) => [cx + r * Math.cos(q * (k - 1 + u)), cy + r * Math.sin(q * (k - 1 + u))]
  const segs: [number, (u: number) => number[], (u: number) => number][] = [
    [st, (u) => [x0 + r + st * u, y0], () => 0],
    [ar, arc(x0 + size - r, y0 + r, 0), (u) => q * u],
    [st, (u) => [x0 + size, y0 + r + st * u], () => q],
    [ar, arc(x0 + size - r, y0 + size - r, 1), (u) => q * (1 + u)],
    [st, (u) => [x0 + size - r - st * u, y0 + size], () => 2 * q],
    [ar, arc(x0 + r, y0 + size - r, 2), (u) => q * (2 + u)],
    [st, (u) => [x0, y0 + size - r - st * u], () => 3 * q],
    [ar, arc(x0 + r, y0 + r, 3), (u) => q * (3 + u)],
  ]
  const length = 4 * (st + ar)
  const at = (d: number): [number, number, number] => {
    let i = 0
    while (i < segs.length - 1 && d > segs[i][0]) {
      d -= segs[i][0]
      i++
    }
    const u = segs[i][0] > 0 ? Math.min(1, d / segs[i][0]) : 0
    const [x, y] = segs[i][1](u)
    return [x, y, segs[i][2](u)]
  }
  return { length, at }
}

/** The progress line's points for a shape: in the bar a straight line along the top edge, in
 * the mini player a ring round the cover, and between them the line walked with every bend
 * eased straight by how far along it is (so its start only moves a little). */
export function linePoints(g: Geometry): [number, number][] {
  const m = g.mini
  const size = g.cs + 5
  const R = ring(g.cx - 2.5, g.cy - 2.5, size, Math.min(size / 2, g.cr + 1.5))
  const len = g.w + (R.length - g.w) * m
  const [rx, ry] = R.at(0)
  let x = rx * m
  let y = 0.5 + (ry - 0.5) * m
  let fx = rx
  let fy = ry
  const pts: [number, number][] = []
  for (let k = 0; k <= STEPS; k++) {
    const [ex, ey] = R.at((k / STEPS) * R.length)
    pts.push([x + m * (ex - fx), y + m * (ey - fy)]) // (exactly on the ring when it's one)
    const th = R.at(((k + 0.5) / STEPS) * R.length)[2]
    x += (Math.cos(m * th) * len) / STEPS
    y += (Math.sin(m * th) * len) / STEPS
    fx += (Math.cos(th) * R.length) / STEPS
    fy += (Math.sin(th) * R.length) / STEPS
  }
  return pts
}

const svgPath = (pts: [number, number][]) => pts.map(([x, y], k) => `${k ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`).join('')

export function trackPath(pts: [number, number][]): string {
  return svgPath(pts)
}

/** The played part, as a path of its own up to the spot (a dash pattern along the line would
 * do, but Safari repeats it). */
export function playedPath(pts: [number, number][], fraction: number): string {
  const f = Math.max(0, Math.min(1, fraction)) * (pts.length - 1)
  if (f <= 0) return ''
  const k = Math.floor(f)
  const out = pts.slice(0, k + 1)
  if (k < pts.length - 1) {
    const [ax, ay] = pts[k]
    const [bx, by] = pts[k + 1]
    const u = f - k
    out.push([ax + (bx - ax) * u, ay + (by - ay) * u])
  }
  return svgPath(out)
}
