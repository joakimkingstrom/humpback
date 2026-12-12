/**
 * Drawing for the crate (Library → Albums and the artist page): a cover's main colour, the
 * back of its sleeve (the track list), and wear and tear. All drawn on canvases in the
 * browser and kept, so each is drawn once per album. Without a canvas (tests), they give null.
 */

export type Rgb = [number, number, number]
export type BackTrack = { title: string; duration_ms?: number | null; item_key?: number }

/** Where a sleeve back's songs are, on its 400 × 400 face as it reads (two sides; rows shrink
 * to fit, and a long list ends with how many more): each song's place, its baseline, and the
 * row it has (to click on a flipped album's back). */
export function backRows(count: number): { k: number; side: 0 | 1; at: number; x: number; y: number; row: number; width: number }[] {
  const room = 232
  const shown = Math.min(count, 2 * Math.floor(room / 13))
  const rowsPerSide = Math.max(1, Math.ceil(shown / 2))
  const row = Math.min(33, room / rowsPerSide)
  return Array.from({ length: shown }, (_, k) => {
    const side = k < rowsPerSide ? 0 : 1
    const at = side ? k - rowsPerSide : k
    return { k, side, at, x: 36 + side * 176, y: 98 + at * row, row, width: 160 }
  })
}

/** A seeded random number generator (the same album always looks the same). */
export function seeded(seed: number): () => number {
  let s = (Math.abs(Math.floor(seed)) % 2147483646) + 1
  return () => (s = (s * 16807) % 2147483647) / 2147483647
}

function canvas(width = 400, height = width): [HTMLCanvasElement, CanvasRenderingContext2D] | null {
  if (typeof document === 'undefined') return null
  const c = document.createElement('canvas')
  c.width = width
  c.height = height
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
    let r = 0,
      gr = 0,
      b = 0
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

/** The line by the barcode: the record label (as the library has it: no ℗, it may be wrong) and the
 * year; without a label, a made-up catalogue number. */
export function backLine(seed: number, studio: string | null | undefined, year: number | null | undefined): string {
  return [studio?.trim() ? studio.trim().toUpperCase() : `PLX-${seed}`, year].filter(Boolean).join('  ·  ')
}

/**
 * The back of a sleeve: the cover's main colour, a pattern, the track list in two sides,
 * the record label (the library's, else a made-up catalogue number) and the year, and a barcode. Mirrored left to right: seen from behind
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
  studio = null,
  scale = 1,
}: {
  seed: number
  colour: Rgb
  title: string
  artist: string | null | undefined
  year: number | null | undefined
  tracks: BackTrack[] | null
  studio?: string | null
  /** Drawn this many times bigger (the same layout): sharp when it's shown big, flipped. */
  scale?: number
}): string | null {
  const made = canvas(400 * scale)
  const out = canvas(400 * scale)
  if (!made || !out) return null
  const [c, g] = made
  g.scale(scale, scale)
  const r = seeded(seed * 2711 + 99)
  g.fillStyle = rgb(colour, 0.85)
  g.fillRect(0, 0, 400, 400)
  g.strokeStyle = g.fillStyle = 'rgba(255,255,255,.09)'
  g.lineWidth = 2
  const kind = Math.floor(r() * 4)
  if (kind === 0)
    for (let k = -400; k < 400; k += 16) {
      g.beginPath()
      g.moveTo(k, 0)
      g.lineTo(k + 400, 400)
      g.stroke()
    }
  if (kind === 1)
    for (let y = 10; y < 400; y += 18)
      for (let x = 10 + (y % 36 ? 9 : 0); x < 400; x += 18) {
        g.beginPath()
        g.arc(x, y, 2.4, 0, 7)
        g.fill()
      }
  if (kind === 2)
    for (let k = 1; k < 14; k++) {
      g.beginPath()
      g.arc(320, 330, k * 26, 0, 7)
      g.stroke()
    }
  if (kind === 3)
    for (let y = 20; y < 400; y += 16) {
      g.beginPath()
      for (let x = 0; x <= 400; x += 10) g.lineTo(x, y + Math.sin(x / 22 + y) * 4)
      g.stroke()
    }
  g.fillStyle = 'rgba(0,0,0,.28)'
  g.fillRect(22, 58, 356, 262)
  g.fillStyle = 'rgba(255,255,255,.95)'
  g.font = '700 17px "Space Grotesk", system-ui, sans-serif'
  g.fillText(fit(g, (artist ?? '').toUpperCase(), 352), 24, 32)
  g.fillStyle = 'rgba(255,255,255,.75)'
  g.font = '500 13px Inter, system-ui, sans-serif'
  g.fillText(fit(g, title, 352), 24, 49)

  const list = tracks ?? []
  const rows = backRows(list.length)
  const shown = rows.length
  for (const { k, side, at, x, y, row } of rows) {
    const lengths = row >= 24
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
  g.fillText(fit(g, backLine(seed, studio, year), 260), 24, 352)
  g.fillStyle = '#f4f1ea'
  g.fillRect(300, 334, 78, 44)
  g.fillStyle = '#111'
  for (let x = 304; x < 374; x += 2) if (r() > 0.4) g.fillRect(x, 337, r() > 0.7 ? 2 : 1, 32)

  const [o, og] = out
  og.translate(400 * scale, 0)
  og.scale(-1, 1)
  og.drawImage(c, 0, 0)
  return o.toDataURL('image/jpeg', 0.85)
}

/** Where wear starts and gets heavy, as how far up the albums played an album is (0 the least
 * played, 1 the most): the lower 60 % show none; from there it builds; the top tenth are heavily
 * worn, and the top 2 % the worst, with the outline of the record itself showing through the
 * sleeve. (Chosen in docs/mockups/album-browser.html.) */
export const WEAR = { from: 0.6, heavy: 0.9, worst: 0.98 } as const

/** Wear from 0 (none) to 1 (the worst), by where the album stands among those played (`rank`,
 * 0 to 1, from the server), not by a number of plays: the same few albums wear whatever
 * the library's listening adds up to. An album with no plays has none. */
export function wearLevel(plays: number | null | undefined, rank: number | null | undefined): number {
  if (!plays || plays <= 0 || rank == null || rank < WEAR.from) return 0
  if (rank < WEAR.heavy) return (0.55 * (rank - WEAR.from)) / (WEAR.heavy - WEAR.from)
  if (rank < WEAR.worst) return 0.55 + (0.3 * (rank - WEAR.heavy)) / (WEAR.worst - WEAR.heavy)
  return 0.85 + (0.15 * (rank - WEAR.worst)) / (1 - WEAR.worst)
}

/** What the wear is called, from the album's mint sleeve to a well-worn one. */
export function wearName(level: number, sealed: boolean): string {
  if (sealed) return 'Sealed'
  if (level <= 0) return 'Mint'
  if (level < 0.3) return 'Very good'
  if (level < 0.6) return 'Good'
  if (level < 0.85) return 'Well loved'
  return 'Worn out'
}

/** "In your top 5 %" of the albums played, for the ones that stand high enough to wear. */
export function wearRank(rank: number | null | undefined): string | null {
  if (rank == null || rank < WEAR.from) return null
  return `in your top ${Math.max(1, Math.round((1 - rank) * 100))} % of played albums`
}

/** Seeds one after another (1000, 1037…) give nearly the same first numbers, so they're scrambled first. */
function mixed(seed: number): () => number {
  let h = Math.floor(seed) | 0
  h = Math.imul(h ^ (h >>> 16), 0x45d9f3b)
  h = Math.imul(h ^ (h >>> 16), 0x45d9f3b)
  h ^= h >>> 16
  return seeded((h >>> 0) % 2147483646)
}

export type SleeveType = 'rigid' | 'bag' | 'flap' | 'wrap'
export const SLEEVE_TYPES: SleeveType[] = ['rigid', 'bag', 'flap', 'wrap']
type Pad = { l: number; r: number; t: number; b: number }

/** The four kinds of plastic sleeve, each a little bigger than the album (as a fraction of the
 * cover): the extra at the left, right, top and bottom. */
export const SLEEVES: Record<SleeveType, { name: string; pad: Pad }> = {
  rigid: { name: 'Rigid pocket', pad: { l: 0.035, r: 0.035, t: 0.02, b: 0.04 } },
  bag: { name: 'Frosty bag', pad: { l: 0.03, r: 0.05, t: 0.025, b: 0.05 } },
  flap: { name: 'Flap sleeve', pad: { l: 0.03, r: 0.03, t: 0.15, b: 0.035 } },
  wrap: { name: 'Shrink-wrap', pad: { l: 0.016, r: 0.016, t: 0.016, b: 0.016 } },
}
const FLAP_CUT = 0.06

/** A sleeve drawn: its picture, how much it overhangs the album, and the shape to cut the reflections to. */
export type PlasticArt = { url: string; pad: Pad; clip: string | null; round: string }

const sleeveCache = new Map<string, PlasticArt | null>()

/** Draws one: the milky margin where it overhangs, the edges (the thing that tells it's plastic),
 * seams, creases and corners. Kept per kind and album. */
export function plasticSleeve(type: SleeveType, seed: number): PlasticArt | null {
  const key = `${type}:${seed}`
  if (sleeveCache.has(key)) return sleeveCache.get(key)!
  const u = 480
  const { pad } = SLEEVES[type]
  const W = Math.round(u * (1 + pad.l + pad.r))
  const H = Math.round(u * (1 + pad.t + pad.b))
  const ax = pad.l * u
  const ay = pad.t * u // where the album is in it
  const made = canvas(W, H)
  if (!made) return null
  const [c, g] = made
  const r = mixed(seed * 13 + 5)
  g.lineJoin = 'round'
  g.lineCap = 'round'
  const rr = (x: number, y: number, w: number, h: number, k: number) => {
    g.beginPath()
    g.moveTo(x + k, y)
    g.arcTo(x + w, y, x + w, y + h, k)
    g.arcTo(x + w, y + h, x, y + h, k)
    g.arcTo(x, y + h, x, y, k)
    g.arcTo(x, y, x + w, y, k)
    g.closePath()
  }
  /** The margin where the plastic overhangs the album: the shape minus the album. */
  const margin = (shape: () => void, fill: string) => {
    shape()
    g.rect(ax, ay, u, u)
    g.fillStyle = fill
    g.fill('evenodd')
  }
  const line = (x1: number, y1: number, x2: number, y2: number, col: string, w: number) => {
    g.strokeStyle = col
    g.lineWidth = w
    g.beginPath()
    g.moveTo(x1, y1)
    g.lineTo(x2, y2)
    g.stroke()
  }
  /** Soft folds across the plastic: a pale band with a bright and a dark edge. */
  const wrinkles = (n: number, strength: number) => {
    for (let k = 0; k < n; k++) {
      const x = r() * W,
        y = r() * H,
        a = 0.5 + (r() - 0.5) * 1.5,
        len = 90 + r() * 230,
        w = 5 + r() * 16
      const dx = Math.cos(a) * len,
        dy = Math.sin(a) * len,
        nx = (-Math.sin(a) * w) / 2,
        ny = (Math.cos(a) * w) / 2
      line(x, y, x + dx, y + dy, `rgba(255,255,255,${0.04 * strength})`, w)
      line(x + nx, y + ny, x + dx + nx, y + dy + ny, `rgba(255,255,255,${(0.1 + r() * 0.12) * strength})`, 1.2)
      line(x - nx, y - ny, x + dx - nx, y + dy - ny, `rgba(0,0,0,${0.08 * strength})`, 1.2)
    }
  }
  let clip: string | null = null
  if (type === 'rigid') {
    const outer = () => rr(1, 1, W - 2, H - 2, 18)
    outer()
    g.fillStyle = 'rgba(255,255,255,.04)'
    g.fill()
    margin(outer, 'rgba(232,240,248,.14)')
    // The rolled edge: left, bottom and right are sealed; the top is open.
    const sides = (k: number, rad: number) => {
      g.beginPath()
      g.moveTo(k, k + 4)
      g.lineTo(k, H - k - rad)
      g.arcTo(k, H - k, k + rad, H - k, rad)
      g.lineTo(W - k - rad, H - k)
      g.arcTo(W - k, H - k, W - k, H - k - rad, rad)
      g.lineTo(W - k, k + 4)
    }
    const stroke = (k: number, rad: number, col: string, w: number) => {
      sides(k, rad)
      g.strokeStyle = col
      g.lineWidth = w
      g.stroke()
    }
    stroke(0.8, 18, 'rgba(0,0,0,.45)', 1.4) // where it meets the dark
    stroke(3.5, 16, 'rgba(255,255,255,.7)', 6) // the bright rolled rim
    stroke(8, 14, 'rgba(0,0,0,.32)', 2) // its shadow just inside
    stroke(12, 12, 'rgba(255,255,255,.28)', 1.2)
    stroke(19, 10, 'rgba(255,255,255,.16)', 6) // the weld, a paler band
    line(4, 3.5, W - 4, 3.5, 'rgba(255,255,255,.5)', 3) // the open top, thinner
    line(4, 6.5, W - 4, 6.5, 'rgba(0,0,0,.22)', 1.6)
    for (const [cx, cy] of [
      [14, H - 14],
      [W - 14, H - 14],
    ]) {
      const gl = g.createRadialGradient(cx, cy, 0, cx, cy, 26)
      gl.addColorStop(0, 'rgba(255,255,255,.6)')
      gl.addColorStop(1, 'rgba(255,255,255,0)')
      g.fillStyle = gl
      g.fillRect(cx - 30, cy - 30, 60, 60)
    }
    wrinkles(2, 0.5)
  } else if (type === 'bag') {
    const outer = () => rr(1, 1, W - 2, H - 2, 8)
    outer()
    g.fillStyle = 'rgba(238,243,248,.1)'
    g.fill()
    margin(outer, 'rgba(238,243,248,.1)')
    wrinkles(9, 1)
    // Heat-sealed on the right and along the bottom: a flat paler band with a bead along its inside.
    g.fillStyle = 'rgba(255,255,255,.13)'
    g.fillRect(W - 24, 2, 22, H - 4)
    g.fillRect(2, H - 24, W - 4, 22)
    line(W - 24, 6, W - 24, H - 6, 'rgba(255,255,255,.42)', 1.6)
    line(W - 22.4, 6, W - 22.4, H - 6, 'rgba(0,0,0,.14)', 1.2)
    line(6, H - 24, W - 6, H - 24, 'rgba(255,255,255,.42)', 1.6)
    line(6, H - 22.4, W - 6, H - 22.4, 'rgba(0,0,0,.14)', 1.2)
    g.setLineDash([3, 3])
    line(W - 12, 8, W - 12, H - 8, 'rgba(255,255,255,.3)', 1)
    line(8, H - 12, W - 8, H - 12, 'rgba(255,255,255,.3)', 1)
    g.setLineDash([])
    outer()
    g.strokeStyle = 'rgba(255,255,255,.6)'
    g.lineWidth = 3.4
    g.stroke()
    rr(0.5, 0.5, W - 1, H - 1, 8)
    g.strokeStyle = 'rgba(0,0,0,.32)'
    g.lineWidth = 1
    g.stroke()
    for (let k = 0; k < 500; k++) {
      g.fillStyle = `rgba(255,255,255,${0.04 + r() * 0.06})` // frosted
      g.fillRect(r() * W, r() * H, 1.4, 1.4)
    }
  } else if (type === 'flap') {
    const fy = ay - 8
    const cut = FLAP_CUT * u
    const outer = () => {
      g.beginPath()
      g.moveTo(1, fy)
      g.lineTo(cut, 1)
      g.lineTo(W - cut, 1)
      g.lineTo(W - 1, fy)
      g.lineTo(W - 1, H - 1)
      g.lineTo(1, H - 1)
      g.closePath()
    }
    outer()
    g.fillStyle = 'rgba(238,243,248,.07)'
    g.fill()
    margin(outer, 'rgba(238,243,248,.09)')
    // The flap folds over: two layers, a little frostier, with the fold along its foot.
    g.beginPath()
    g.moveTo(1, fy)
    g.lineTo(cut, 1)
    g.lineTo(W - cut, 1)
    g.lineTo(W - 1, fy)
    g.closePath()
    g.fillStyle = 'rgba(238,243,248,.1)'
    g.fill()
    const fold = g.createLinearGradient(0, fy - 5, 0, fy + 9)
    fold.addColorStop(0, 'rgba(255,255,255,0)')
    fold.addColorStop(0.4, 'rgba(255,255,255,.4)')
    fold.addColorStop(0.6, 'rgba(0,0,0,.2)')
    fold.addColorStop(1, 'rgba(0,0,0,0)')
    g.fillStyle = fold
    g.fillRect(2, fy - 5, W - 4, 14)
    line(4, fy, W - 4, fy, 'rgba(255,255,255,.5)', 1.6)
    wrinkles(6, 1.1)
    outer()
    g.strokeStyle = 'rgba(255,255,255,.55)'
    g.lineWidth = 3.6
    g.stroke()
    outer()
    g.strokeStyle = 'rgba(0,0,0,.34)'
    g.lineWidth = 1
    g.stroke()
    line(8, fy + 3, 8, H - 8, 'rgba(255,255,255,.2)', 2) // the side seams
    line(W - 8, fy + 3, W - 8, H - 8, 'rgba(255,255,255,.2)', 2)
    for (const [cx, cy] of [
      [cut * 0.55, fy * 0.5],
      [W - cut * 0.55, fy * 0.5],
    ]) {
      // cut corners catch the light
      const gl = g.createRadialGradient(cx, cy, 0, cx, cy, 22)
      gl.addColorStop(0, 'rgba(255,255,255,.45)')
      gl.addColorStop(1, 'rgba(255,255,255,0)')
      g.fillStyle = gl
      g.fillRect(cx - 24, cy - 24, 48, 48)
    }
    const pc = (v: number, total: number) => `${((v / total) * 100).toFixed(2)}%`
    clip = `polygon(0% ${pc(fy, H)}, ${pc(cut, W)} 0%, ${pc(W - cut, W)} 0%, 100% ${pc(fy, H)}, 100% 100%, 0% 100%)`
  } else {
    const outer = () => rr(1, 1, W - 2, H - 2, 5)
    outer()
    g.fillStyle = 'rgba(255,255,255,.035)'
    g.fill()
    // Tight: a seal across the top and bottom, a seam down the front, and the corners tucked in.
    g.fillStyle = 'rgba(255,255,255,.1)'
    g.fillRect(2, 2, W - 4, 11)
    g.fillRect(2, H - 13, W - 4, 11)
    line(3, 13, W - 3, 13, 'rgba(255,255,255,.4)', 1.4)
    line(3, H - 13, W - 3, H - 13, 'rgba(255,255,255,.4)', 1.4)
    line(3, 14.5, W - 3, 14.5, 'rgba(0,0,0,.14)', 1)
    line(3, H - 11.5, W - 3, H - 11.5, 'rgba(0,0,0,.14)', 1)
    const sx = ax + u * 0.05
    line(sx, 14, sx, H - 14, 'rgba(255,255,255,.34)', 1.6)
    line(sx + 1.8, 14, sx + 1.8, H - 14, 'rgba(0,0,0,.14)', 1.2)
    for (const [cx, cy, dx, dy] of [
      [1, 1, 1, 1],
      [W - 1, 1, -1, 1],
      [1, H - 1, 1, -1],
      [W - 1, H - 1, -1, -1],
    ]) {
      const t = 24 + r() * 8
      g.beginPath()
      g.moveTo(cx, cy)
      g.lineTo(cx + dx * t, cy)
      g.lineTo(cx, cy + dy * t)
      g.closePath()
      g.fillStyle = 'rgba(255,255,255,.4)'
      g.fill()
      g.strokeStyle = 'rgba(0,0,0,.28)'
      g.lineWidth = 1
      g.stroke()
      g.strokeStyle = 'rgba(255,255,255,.55)'
      g.beginPath()
      g.moveTo(cx + dx * t, cy)
      g.lineTo(cx, cy + dy * t)
      g.stroke()
    }
    wrinkles(3, 0.7)
    outer()
    g.strokeStyle = 'rgba(255,255,255,.68)'
    g.lineWidth = 3.4
    g.stroke()
    rr(0.5, 0.5, W - 1, H - 1, 5)
    g.strokeStyle = 'rgba(0,0,0,.3)'
    g.lineWidth = 1
    g.stroke()
  }
  const art = {
    url: c.toDataURL('image/png'),
    pad,
    clip,
    round: type === 'rigid' ? '3.6% / 3.2%' : type === 'bag' ? '1.6%' : type === 'wrap' ? '1%' : '',
  }
  sleeveCache.set(key, art)
  return art
}

/** The five kinds of reflection on a sleeve: a CSS background that slides sideways as the sleeve
 * moves (`--gp`, 0 to 1), so the light seems to move over it. `size` and `pos` give each layer's
 * size and how far it slides. */
export const GLARES: { name: string; bg: string; size?: string; pos?: number[] }[] = [
  {
    name: 'Band and streak',
    bg: 'linear-gradient(100deg, transparent 38%, rgba(255,255,255,.36) 44%, rgba(255,255,255,.1) 50%, transparent 52.5%, transparent 60%, rgba(255,255,255,.26) 61.2%, transparent 63.5%)',
  },
  {
    name: 'Two columns',
    bg: 'linear-gradient(90deg, transparent 30%, rgba(255,255,255,.3) 36%, transparent 43%, transparent 62%, rgba(255,255,255,.26) 68%, transparent 76%), repeating-linear-gradient(180deg, transparent 0 13px, rgba(255,255,255,.035) 13px 17px, transparent 17px 31px, rgba(255,255,255,.025) 31px 33px)',
    size: '240% 100%, 100% 100%',
    pos: [1, 0],
  },
  {
    name: 'Window',
    bg: 'radial-gradient(ellipse 14% 11% at 30% 26%, rgba(255,255,255,.5), rgba(255,255,255,.12) 55%, transparent 100%), linear-gradient(112deg, transparent 20%, rgba(255,255,255,.12) 28%, transparent 36%)',
    size: '190% 100%, 190% 100%',
  },
  {
    name: 'Haze',
    bg: 'linear-gradient(115deg, rgba(255,255,255,.26), transparent 30%, transparent 52%, rgba(255,255,255,.2) 84%, rgba(255,255,255,.05))',
  },
  { name: 'Matte', bg: 'linear-gradient(120deg, rgba(255,255,255,.1), transparent 48%, rgba(255,255,255,.05))' },
]

/** Which kind of sleeve and which reflection an album's plastic has: always the same for the album. */
export function plasticKind(seed: number): { type: SleeveType; glare: number } {
  const r = mixed(seed * 3 + 9)
  return { type: SLEEVE_TYPES[Math.floor(r() * SLEEVE_TYPES.length)]!, glare: Math.floor(r() * GLARES.length) }
}

/** The CSS for a reflection (the background, its size and where it sits for `--gp`). */
export function glareStyle(glare: number): { background: string; backgroundSize: string; backgroundPosition: string } {
  const g = GLARES[glare] ?? GLARES[0]!
  return {
    background: g.bg,
    backgroundSize: g.size ?? '240% 100%',
    backgroundPosition: (g.pos ?? [1]).map((m) => `calc(var(--gp, .5) * 100% * ${m}) 0`).join(','),
  }
}

/** How far to slide the reflection (0 to 1) for an album `d` places from the one in front, lying
 * at `angle` degrees and `lift` (0 to 1) of the way through a flip. */
export const glarePosition = (d: number, angle: number, lift = 0) =>
  Math.max(0, Math.min(1, 0.5 - d * 0.09 + (angle / 90) * 0.25 + lift * 0.5))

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
    const side = Math.floor(r() * 4),
      along = r() * 400,
      depth = Math.pow(r(), 2.2) * edge
    const [x, y] = [
      [along, depth],
      [400 - depth, along],
      [along, 400 - depth],
      [depth, along],
    ][side]
    g.fillStyle = `rgba(250,246,236,${0.25 + r() * 0.5})`
    g.fillRect(x, y, 1 + r() * 2.5, 1 + r() * 2.5)
  }
  for (const [cx, cy] of [
    [0, 0],
    [400, 0],
    [0, 400],
    [400, 400],
  ]) {
    const grd = g.createRadialGradient(cx, cy, 0, cx, cy, 10 + 26 * level)
    grd.addColorStop(0, `rgba(250,246,236,${0.75 * level})`)
    grd.addColorStop(1, 'rgba(250,246,236,0)')
    g.fillStyle = grd
    g.fillRect(cx - 40, cy - 40, 80, 80)
  }
  for (let k = 0; k < 40 * level; k++) {
    const x = r() * 400,
      y = r() * 400,
      len = 8 + r() * 40,
      a = (r() - 0.5) * 1.2
    g.strokeStyle = `rgba(255,255,255,${0.08 + r() * 0.16})`
    g.lineWidth = 0.6 + r()
    g.beginPath()
    g.moveTo(x, y)
    g.lineTo(x + Math.cos(a) * len, y + Math.sin(a) * len)
    g.stroke()
  }
  if (level >= 0.6) {
    const cx = r() > 0.5 ? 400 : 0,
      cy = r() > 0.5 ? 400 : 0,
      sx = cx ? -1 : 1,
      sy = cy ? -1 : 1
    const s = 40 + 40 * level
    g.lineWidth = 1.5
    g.strokeStyle = 'rgba(255,255,255,.45)'
    g.beginPath()
    g.moveTo(cx + sx * s, cy)
    g.lineTo(cx, cy + sy * s * 0.9)
    g.stroke()
    g.strokeStyle = 'rgba(0,0,0,.35)'
    g.beginPath()
    g.moveTo(cx + sx * (s + 2), cy)
    g.lineTo(cx, cy + sy * (s * 0.9 + 2))
    g.stroke()
  }
  if (level >= 0.85) {
    // The worst: the record's own outline rubbed through the cardboard, a pale ring with a
    // darker edge just inside it.
    const strength = Math.min(1, (level - 0.7) / 0.3)
    g.save()
    g.translate(200, 200)
    g.lineWidth = 7
    g.strokeStyle = `rgba(250,246,236,${0.34 * strength})`
    g.beginPath()
    g.arc(0, 0, 176, 0, Math.PI * 2)
    g.stroke()
    g.lineWidth = 2
    g.strokeStyle = `rgba(0,0,0,${0.2 * strength})`
    g.beginPath()
    g.arc(0, 0, 172, 0, Math.PI * 2)
    g.stroke()
    g.restore()
    const x0 = 60 + r() * 160,
      len = 50 + r() * 90
    g.fillStyle = 'rgba(245,240,228,.85)'
    g.fillRect(x0, 0, len, 3)
    g.fillStyle = 'rgba(0,0,0,.4)'
    g.fillRect(x0, 3, len, 1.5)
  }
  const url = c.toDataURL('image/png')
  wearCache.set(key, url)
  return url
}

/** The size of the record a release comes on, in inches: albums (and everything that isn't
 * one of the others: compilations, live albums, soundtracks) 12, EPs and demos 10, singles 7. */
export function recordInches(releaseType: string | null | undefined): 12 | 10 | 7 {
  const type = (releaseType ?? '').toLowerCase()
  if (type === 'single') return 7
  if (type === 'ep' || type === 'demo') return 10
  return 12
}

/** How big its sleeve is next to a 12-inch one's. */
export const sleeveScale = (inches: number) => inches / 12

const SPECIAL = /remaster|deluxe|anniversary|expanded|limited|special edition|collector|reissue|picture disc|bonus|\bedition\b/i

/** Whether a title says it's a special edition (a remaster, a deluxe, an anniversary…): the
 * ones pressed on coloured vinyl. */
export const isSpecialEdition = (title: string) => SPECIAL.test(title)

/** How an album's record is pressed: black, or coloured (and which way: `kind` 0 one colour, 1
 * splattered, 2 a pinwheel; none: any). Coloured vinyl is mostly a thing of the last couple of
 * decades: about half the records from 2006 on, a quarter of those from the early 2000s, and
 * now and then an older one, in one colour only. A special edition (a remaster, a deluxe…) is
 * always coloured. The same every time for the album. */
export function vinylOf(seed: number, title: string, year: number | null | undefined): { coloured: boolean; kind?: number } {
  if (isSpecialEdition(title)) return { coloured: true }
  const roll = mixed(seed * 7919 + 5)()
  if (year != null && year >= 2006) return { coloured: roll < 0.5 }
  if (year != null && year >= 2000) return { coloured: roll < 0.25 }
  return roll < 0.0625 ? { coloured: true, kind: 0 } : { coloured: false }
}

const GROOVES = 'repeating-radial-gradient(circle, rgb(0 0 0 / .12) 0 1.5px, rgb(255 255 255 / .03) 1.5px 3px)'
const LIGHT =
  'conic-gradient(from 20deg, transparent, rgb(255 255 255 / .16) 6%, transparent 14%, transparent 45%, rgb(255 255 255 / .1) 55%, transparent 68%)'

/** A record's label is the same real size on a 7, 10 and 12 inch record (and so is the hole in
 * it), so a smaller record has a bigger share of label: 32 % of a 12 inch one's width. How far
 * in from each side the label starts, in percent. */
export const labelInset = (inches: number) => (100 - (32 * 12) / inches) / 2

const splatCache = new Map<number, string | null>()

/** Colour vinyl splatter, as pressed: the colour bursts out from the label in drops and streaks,
 * clumped and uneven, densest near the middle, on a solid, a clear, a white or a dark base.
 * Drawn once per album. */
function splatter(seed: number): string | null {
  if (splatCache.has(seed)) return splatCache.get(seed)!
  const S = 480
  const R = S / 2
  const made = canvas(S)
  if (!made) return null
  const [c, g] = made
  const r = mixed(seed * 3 + 1)
  const hue = Math.floor(r() * 360)
  const style = Math.floor(r() * 4) // 0 solid, dark streaks · 1 clear, bright drops · 2 dark, a bright burst · 3 white, grey-blue burst
  const CLEAR = ['#e5322d', '#f6c90e', '#1f7ae0', '#2fb457', '#f28a1c']
  let base: string
  let colours: string[]
  let glow: string | null = null
  if (style === 0) {
    base = `hsl(${hue} 88% 50%)`
    colours = ['#101010', '#101010', '#101010', `hsl(${(hue + 35) % 360} 90% 58%)`, `hsl(${(hue + 320) % 360} 80% 38%)`]
  } else if (style === 1) {
    base = 'rgb(228 231 229)'
    colours = [...Array.from({ length: 4 }, () => CLEAR[Math.floor(r() * CLEAR.length)]!), '#161616']
  } else if (style === 2) {
    base = `hsl(${(hue + 300) % 360} 55% 13%)`
    glow = `hsl(${hue} 80% 62%)`
    colours = [`hsl(${hue} 80% 62%)`, `hsl(${hue} 85% 72%)`, `hsl(${(hue + 40) % 360} 100% 58%)`, `hsl(${(hue + 55) % 360} 100% 62%)`]
  } else {
    base = '#eceff1'
    colours = ['#8fa6bd', '#a9bccd', '#6f879f', '#1c2127', '#1c2127', '#2c3a47']
  }
  g.fillStyle = base
  g.fillRect(0, 0, S, S)
  g.translate(R, R)
  if (glow) {
    // The colour pooled round the label.
    const grd = g.createRadialGradient(0, 0, R * 0.15, 0, 0, R * 0.6)
    grd.addColorStop(0, glow)
    grd.addColorStop(1, 'rgba(0,0,0,0)')
    g.globalAlpha = 0.7
    g.fillStyle = grd
    g.beginPath()
    g.arc(0, 0, R * 0.6, 0, Math.PI * 2)
    g.fill()
    g.globalAlpha = 1
  }
  try {
    g.filter = 'blur(0.8px)'
  } catch {
    // (not everywhere: just sharper)
  }
  const streak = (a: number, r0: number, r1: number, w: number, col: string, alpha: number) => {
    g.save()
    g.rotate(a)
    g.globalAlpha = alpha
    g.fillStyle = col
    // A thin tail and a round head at the outer end, like a drop thrown outwards.
    g.beginPath()
    g.moveTo(r0, -w * 0.18)
    g.lineTo(r1, -w * 0.62)
    g.lineTo(r1, w * 0.62)
    g.lineTo(r0, w * 0.18)
    g.closePath()
    g.fill()
    g.beginPath()
    g.ellipse(r1, 0, w * 1.25, w, 0, 0, Math.PI * 2)
    g.fill()
    g.restore()
  }
  // The drops fall in clumps: some directions get more than others.
  const lobes = 2 + Math.floor(r() * 4)
  const phase = r() * Math.PI * 2
  const evenness = 0.25 + r() * 0.35
  const dense = (): number => {
    for (;;) {
      const a = r() * Math.PI * 2
      if (r() < evenness + (1 - evenness) * (0.5 + 0.5 * Math.sin(lobes * a + phase))) return a
    }
  }
  const n = (style === 1 ? 110 : 85) + Math.floor(r() * 60)
  for (let k = 0; k < n; k++) {
    const a = dense()
    const reach = 0.2 + 0.8 * Math.pow(r(), style === 1 ? 1.1 : 1.6) // how far out the head lands
    const blob = r() < 0.22 // a round drop with no tail
    const r1 = R * reach
    const r0 = blob ? r1 - 2 : R * (0.14 + r() * 0.2) + r() * (r1 - R * 0.2) * 0.5
    if (r1 - r0 < 3) continue
    const w = (style === 1 ? 4 + r() * 8 : 3 + r() * 7) * (0.75 + reach * 0.5) * (blob ? 1.1 : 1)
    const col = colours[Math.floor(r() * colours.length)]!
    streak(a + (r() - 0.5) * 0.08, r0, r1, w * 1.8, col, 0.2) // a soft edge
    streak(a + (r() - 0.5) * 0.08, r0, r1, w, col, 0.93)
  }
  // Fine spatter beyond.
  for (let k = 0; k < 70; k++) {
    const a = dense()
    const d = R * (0.3 + r() * 0.68)
    g.globalAlpha = 0.85
    g.fillStyle = colours[Math.floor(r() * colours.length)]!
    g.beginPath()
    g.arc(Math.cos(a) * d, Math.sin(a) * d, 0.7 + r() * 2.4, 0, Math.PI * 2)
    g.fill()
  }
  const url = c.toDataURL('image/png')
  splatCache.set(seed, url)
  return url
}

const pinCache = new Map<number, string | null>()

function hslRgb(h: number, sat: number, l: number): [number, number, number] {
  const a = sat * Math.min(l, 1 - l)
  const f = (n: number) => {
    const k = (n + h / 30) % 12
    return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1))
  }
  return [f(0), f(8), f(4)].map((v) => Math.round(v * 255)) as [number, number, number]
}

/** A pinwheel, as pressed: two to four wedges of distinct colour (often with white or clear
 * between), curving out from the label, with only a thin soft edge where they meet. */
function pinwheel(seed: number): string | null {
  if (pinCache.has(seed)) return pinCache.get(seed)!
  const S = 360
  const R = S / 2
  const made = canvas(S)
  if (!made) return null
  const [c, g] = made
  const r = mixed(seed * 5 + 3)
  const hue = Math.floor(r() * 360)
  const WHITE: [number, number, number] = [236, 238, 236]
  const pick = (k: number) => hslRgb((hue + k * (80 + Math.floor(r() * 100))) % 360, 0.78, 0.5)
  const kind = Math.floor(r() * 3)
  const c1 = pick(0),
    c2 = pick(1),
    c3 = pick(2)
  const wedges = kind === 0 ? [c1, WHITE, c2, WHITE] : kind === 1 ? [c1, c2, c3] : [c1, c2]
  const n = wedges.length
  const twist = (0.35 + r() * 0.5) * (r() < 0.5 ? 1 : -1)
  const turn = r()
  const img = g.createImageData(S, S)
  const edge = 0.05 // how soft a wedge's edge is, of a wedge
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      const dx = x - R + 0.5,
        dy = y - R + 0.5,
        rad = Math.hypot(dx, dy) / R
      let t = (Math.atan2(dy, dx) / (Math.PI * 2) + 1 + turn - twist * rad * 0.5) % 1
      t *= n
      const i = Math.floor(t)
      const f = t - i
      const a = wedges[i % n]!,
        b = wedges[(i + 1) % n]!
      const m = f < 1 - edge ? 0 : (f - (1 - edge)) / edge // blend only in the last bit of a wedge
      const k = m * m * (3 - 2 * m)
      const o = (y * S + x) * 4
      img.data[o] = a[0] + (b[0] - a[0]) * k
      img.data[o + 1] = a[1] + (b[1] - a[1]) * k
      img.data[o + 2] = a[2] + (b[2] - a[2]) * k
      img.data[o + 3] = 255
    }
  }
  g.putImageData(img, 0, 0)
  const url = c.toDataURL('image/png')
  pinCache.set(seed, url)
  return url
}

/** What a record looks like (a CSS background): black, or for a special edition a colour
 * vinyl, the same every time for the album: one colour all through, splattered (the colour
 * bursting out from the label in drops), or a pinwheel of distinct colours. No gradients that
 * blend into each other: they don't exist on real records. `force` picks the kind (0 to 2). */
export function vinylLook(seed: number, special: boolean, force?: number): string {
  if (!special) return [LIGHT, 'repeating-radial-gradient(circle, #111 0 1.5px, #181818 1.5px 3px)'].join(', ')
  const r = mixed(seed * 2654435 + 11)
  const hue = Math.floor(r() * 360)
  const base = `hsl(${hue} 72% 46%)`
  const kind = force ?? Math.floor(r() * 3)
  if (kind === 0) return [LIGHT, GROOVES, base].join(', ') // one colour all through
  // (finer grooves than on a solid colour: the base can be white)
  const art = kind === 1 ? splatter(seed) : pinwheel(seed)
  const fine = `repeating-radial-gradient(circle, rgb(0 0 0 / ${kind === 1 ? '.05' : '.06'}) 0 1px, transparent 1px 3px)`
  return art ? [LIGHT, fine, `url(${art}) center / cover`].join(', ') : [LIGHT, GROOVES, base].join(', ')
}
