/**
 * Drawing for the crate (Library → Albums and the artist page): a cover's main colour, the
 * back of its sleeve (the track list), and wear and tear. All drawn on canvases in the
 * browser and kept, so each is drawn once per album. Without a canvas (tests), they give null.
 */

export type Rgb = [number, number, number]
export type BackTrack = { title: string; duration_ms?: number | null }

/** A seeded random number generator (the same album always looks the same). */
export function seeded(seed: number): () => number {
  let s = (Math.abs(Math.floor(seed)) % 2147483646) + 1
  return () => (s = (s * 16807) % 2147483647) / 2147483647
}

function canvas(size = 400): [HTMLCanvasElement, CanvasRenderingContext2D] | null {
  if (typeof document === 'undefined') return null
  const c = document.createElement('canvas')
  c.width = c.height = size
  let g: CanvasRenderingContext2D | null = null
  try {
    g = c.getContext('2d')
  } catch {
    return null
  }
  return g ? [c, g] : null
}

/** A loaded cover's main colour: the average of a tiny copy of it. */
export function mainColour(img: HTMLImageElement): Rgb | null {
  const made = canvas(12)
  if (!made) return null
  const [, g] = made
  try {
    g.drawImage(img, 0, 0, 12, 12)
    const px = g.getImageData(0, 0, 12, 12).data
    let r = 0, gr = 0, b = 0
    for (let k = 0; k < px.length; k += 4) {
      r += px[k]
      gr += px[k + 1]
      b += px[k + 2]
    }
    const n = px.length / 4
    return [Math.round(r / n), Math.round(gr / n), Math.round(b / n)]
  } catch {
    return null // a cover from elsewhere that can't be read
  }
}

/** The colour shown before a cover's is known. */
export const NO_COLOUR: Rgb = [70, 74, 82]

export const rgb = ([r, g, b]: Rgb, k = 1) => `rgb(${Math.round(r * k)} ${Math.round(g * k)} ${Math.round(b * k)})`

function minutes(ms: number | null | undefined): string {
  if (!ms) return ''
  const s = Math.round(ms / 1000)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** Text cut to fit a width, with an ellipsis. */
function fit(g: CanvasRenderingContext2D, text: string, width: number): string {
  if (g.measureText(text).width <= width) return text
  let t = text
  while (t.length > 1 && g.measureText(t + '…').width > width) t = t.slice(0, -1)
  return t + '…'
}

/**
 * The back of a sleeve: the cover's main colour, a pattern, the track list in two sides,
 * the year and a catalogue number, and a barcode. Mirrored left to right: seen from behind
 * as the record lies it's flipped top to bottom too, which together reads upside down, as a
 * fallen record's back would.
 */
export function sleeveBack({
  seed,
  colour,
  title,
  artist,
  year,
  tracks,
}: {
  seed: number
  colour: Rgb
  title: string
  artist: string | null | undefined
  year: number | null | undefined
  tracks: BackTrack[] | null
}): string | null {
  const made = canvas()
  const out = canvas()
  if (!made || !out) return null
  const [c, g] = made
  const r = seeded(seed * 2711 + 99)
  g.fillStyle = rgb(colour, 0.85)
  g.fillRect(0, 0, 400, 400)
  g.strokeStyle = g.fillStyle = 'rgba(255,255,255,.09)'
  g.lineWidth = 2
  const kind = Math.floor(r() * 4)
  if (kind === 0) for (let k = -400; k < 400; k += 16) { g.beginPath(); g.moveTo(k, 0); g.lineTo(k + 400, 400); g.stroke() }
  if (kind === 1) for (let y = 10; y < 400; y += 18) for (let x = 10 + (y % 36 ? 9 : 0); x < 400; x += 18) { g.beginPath(); g.arc(x, y, 2.4, 0, 7); g.fill() }
  if (kind === 2) for (let k = 1; k < 14; k++) { g.beginPath(); g.arc(320, 330, k * 26, 0, 7); g.stroke() }
  if (kind === 3) for (let y = 20; y < 400; y += 16) { g.beginPath(); for (let x = 0; x <= 400; x += 10) g.lineTo(x, y + Math.sin(x / 22 + y) * 4); g.stroke() }
  g.fillStyle = 'rgba(0,0,0,.28)'
  g.fillRect(22, 58, 356, 262)
  g.fillStyle = 'rgba(255,255,255,.95)'
  g.font = '700 17px "Space Grotesk", system-ui, sans-serif'
  g.fillText(fit(g, (artist ?? '').toUpperCase(), 352), 24, 32)
  g.fillStyle = 'rgba(255,255,255,.75)'
  g.font = '500 13px Inter, system-ui, sans-serif'
  g.fillText(fit(g, title, 352), 24, 49)

  const list = tracks ?? []
  // Two sides; rows shrink to fit, and a long list ends with how many more.
  const room = 232
  const shown = Math.min(list.length, 2 * Math.floor(room / 13))
  const rowsPerSide = Math.max(1, Math.ceil(shown / 2))
  const row = Math.min(33, room / rowsPerSide)
  const lengths = row >= 24
  for (let k = 0; k < shown; k++) {
    const side = k < rowsPerSide ? 0 : 1
    const at = side ? k - rowsPerSide : k
    const x = 36 + side * 176
    const y = 98 + at * row
    if (at === 0) {
      g.fillStyle = 'rgba(255,255,255,.55)'
      g.font = '600 9px Inter, system-ui, sans-serif'
      g.fillText(side ? 'SIDE B' : 'SIDE A', x, y - 16)
    }
    const t = list[k]
    g.fillStyle = 'rgba(255,255,255,.9)'
    g.font = `500 ${row >= 18 ? 11.5 : 9.5}px Inter, system-ui, sans-serif`
    g.fillText(fit(g, `${k + 1}. ${t.title}`, 160), x, y)
    if (lengths && t.duration_ms) {
      g.fillStyle = 'rgba(255,255,255,.55)'
      g.font = '400 10px Inter, system-ui, sans-serif'
      g.fillText(minutes(t.duration_ms), x, y + 13)
    }
  }
  if (shown < list.length) {
    g.fillStyle = 'rgba(255,255,255,.6)'
    g.font = '400 10px Inter, system-ui, sans-serif'
    g.fillText(`+ ${list.length - shown} more`, 212, 312)
  }
  g.fillStyle = 'rgba(255,255,255,.6)'
  g.font = '400 9.5px Inter, system-ui, sans-serif'
  g.fillText(`PLX-${seed}${year ? `  ·  ℗ ${year}` : ''}`, 24, 352)
  g.fillStyle = '#f4f1ea'
  g.fillRect(300, 334, 78, 44)
  g.fillStyle = '#111'
  for (let x = 304; x < 374; x += 2) if (r() > 0.4) g.fillRect(x, 337, r() > 0.7 ? 2 : 1, 32)

  const [o, og] = out
  og.translate(400, 0)
  og.scale(-1, 1)
  og.drawImage(c, 0, 0)
  return o.toDataURL('image/jpeg', 0.85)
}

/** Wear from 0 (new) to 1 (well loved): by plays on a log scale (the first plays show, the
 * hundredth adds little; worn out at WORN_OUT plays), or by age (45 years from new to worn). */
export const WORN_OUT = 150
export type WearMode = 'plays' | 'age' | 'none'
export function wearLevel(mode: WearMode, plays: number | null | undefined, year: number | null | undefined, now = new Date().getFullYear()): number {
  if (mode === 'none') return 0
  if (mode === 'age') return year ? Math.min(1, Math.max(0, (now - year) / 45)) : 0
  return Math.min(1, Math.log1p(plays ?? 0) / Math.log1p(WORN_OUT))
}

/** The filter that fades a worn cover's colours. */
export const wornFilter = (w: number) => (w ? `saturate(${1 - 0.4 * w}) sepia(${0.22 * w}) contrast(${1 - 0.08 * w})` : '')

const wearCache = new Map<string, string | null>()

/** Wear and tear to lay over a sleeve: yellowing, ring wear, rubbed edges and corners,
 * scuffs, and for the well loved, a creased corner and a split seam. Kept per album and
 * level (in steps of 5 %). */
export function wearOverlay(seed: number, wear: number): string | null {
  const level = Math.round(wear * 20) / 20
  if (level <= 0) return null
  const key = `${seed}:${level}`
  if (wearCache.has(key)) return wearCache.get(key)!
  const made = canvas()
  if (!made) return null
  const [c, g] = made
  const r = seeded(seed * 104729 + 7)
  g.fillStyle = `rgba(236, 222, 186, ${0.16 * level})`
  g.fillRect(0, 0, 400, 400)
  g.save()
  g.translate(200 + (r() - 0.5) * 8, 200 + (r() - 0.5) * 8)
  for (let k = 0; k < 160 * level; k++) {
    const a = r() * Math.PI * 2
    g.strokeStyle = `rgba(255,255,255,${(0.05 + r() * 0.12) * level})`
    g.lineWidth = 1 + r() * 3
    g.beginPath()
    g.arc(0, 0, 168 + (r() - 0.5) * 10, a, a + r() * 0.5)
    g.stroke()
  }
  g.restore()
  const edge = 2 + 9 * level
  for (let k = 0; k < 900 * level; k++) {
    const side = Math.floor(r() * 4), along = r() * 400, depth = Math.pow(r(), 2.2) * edge
    const [x, y] = [[along, depth], [400 - depth, along], [along, 400 - depth], [depth, along]][side]
    g.fillStyle = `rgba(250,246,236,${0.25 + r() * 0.5})`
    g.fillRect(x, y, 1 + r() * 2.5, 1 + r() * 2.5)
  }
  for (const [cx, cy] of [[0, 0], [400, 0], [0, 400], [400, 400]]) {
    const grd = g.createRadialGradient(cx, cy, 0, cx, cy, 10 + 26 * level)
    grd.addColorStop(0, `rgba(250,246,236,${0.75 * level})`)
    grd.addColorStop(1, 'rgba(250,246,236,0)')
    g.fillStyle = grd
    g.fillRect(cx - 40, cy - 40, 80, 80)
  }
  for (let k = 0; k < 40 * level; k++) {
    const x = r() * 400, y = r() * 400, len = 8 + r() * 40, a = (r() - 0.5) * 1.2
    g.strokeStyle = `rgba(255,255,255,${0.08 + r() * 0.16})`
    g.lineWidth = 0.6 + r()
    g.beginPath()
    g.moveTo(x, y)
    g.lineTo(x + Math.cos(a) * len, y + Math.sin(a) * len)
    g.stroke()
  }
  if (level >= 0.6) {
    const cx = r() > 0.5 ? 400 : 0, cy = r() > 0.5 ? 400 : 0, sx = cx ? -1 : 1, sy = cy ? -1 : 1
    const s = 40 + 40 * level
    g.lineWidth = 1.5
    g.strokeStyle = 'rgba(255,255,255,.45)'
    g.beginPath(); g.moveTo(cx + sx * s, cy); g.lineTo(cx, cy + sy * s * 0.9); g.stroke()
    g.strokeStyle = 'rgba(0,0,0,.35)'
    g.beginPath(); g.moveTo(cx + sx * (s + 2), cy); g.lineTo(cx, cy + sy * (s * 0.9 + 2)); g.stroke()
  }
  if (level >= 0.85) {
    const x0 = 60 + r() * 160, len = 50 + r() * 90
    g.fillStyle = 'rgba(245,240,228,.85)'
    g.fillRect(x0, 0, len, 3)
    g.fillStyle = 'rgba(0,0,0,.4)'
    g.fillRect(x0, 3, len, 1.5)
  }
  const url = c.toDataURL('image/png')
  wearCache.set(key, url)
  return url
}
