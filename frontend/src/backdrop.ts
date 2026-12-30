/**
 * The Dark and Light themes' background (ThemeBackdrop): a soft glow in the colours of the
 * cover playing, made the same way as the iPhone app's.
 *
 * - A cover is read at 32×32: a 4×4 grid (each cell's average, when that's a colour) and a
 *   palette (its five main colours, as Colours from the cover sums them: accent.ts).
 * - Only colours count: not black, grey or white (`isColour`).
 * - Each colour is toned for the theme (darker in Dark, lighter in Light), then mixed into
 *   the theme's background by the strength.
 * - A cover with no colours, or nothing playing: the background as it is.
 */
import { rgbToHex, type Rgb, type Theme } from './accent'

export type BackdropStyle = 'random' | 'cover' | 'blurred'
/** The background styles, as the settings name them (the iPhone app's names too). */
export const BACKDROP_STYLES: [BackdropStyle, string][] = [
  ['cover', 'Default'],
  ['random', 'Scattered'],
  ['blurred', 'Blurred'],
]
export const DEFAULT_STYLE: BackdropStyle = 'cover'
export const DEFAULT_STRENGTH = 60
export type BackdropSpeed = 'slow' | 'normal' | 'fast'
/** How fast what moves behind the page moves (the glow's drift, and the covers), as the
 * settings name it; the glow's drift is scaled by SPEED_RATE (the iPhone app's too). */
export const SPEEDS: [BackdropSpeed, string][] = [
  ['slow', 'Slow'],
  ['normal', 'Normal'],
  ['fast', 'Fast'],
]
export const SPEED_RATE: Record<BackdropSpeed, number> = { slow: 0.5, normal: 1, fast: 2 }
/** Each theme's own background, when the cover has no colours (and the style has none of its own). */
export const BASE: Record<Theme, string> = { dark: '#0b1c2c', light: '#eaf4f4' }

export const GRID = 4
export const SIDE = 32

/** A colour, not black, grey or white: colourful enough, and neither too dark nor too light. */
export function isColour([r, g, b]: Rgb): boolean {
  const high = Math.max(r, g, b)
  const low = Math.min(r, g, b)
  if (high === 0) return false
  return (high - low) / high >= 0.25 && (high + low) / 510 >= 0.12 && (high + low) / 510 <= 0.92
}

export type CoverColours = {
  /** The 4×4 grid, row by row from the top left: each cell's colour, or null (not a colour). */
  grid: (Rgb | null)[]
  /** Up to five main colours, the most of them first. */
  palette: Rgb[]
}

/** A cover's colours, from its pixels at SIDE×SIDE (RGBA). */
export function readCover(pixels: Uint8ClampedArray, side = SIDE): CoverColours {
  const cell = side / GRID
  const sums = Array.from({ length: GRID * GRID }, () => [0, 0, 0, 0])
  const buckets = Array.from({ length: 12 }, () => ({ weight: 0, rgb: [0, 0, 0] as Rgb }))
  for (let y = 0; y < side; y++) {
    for (let x = 0; x < side; x++) {
      const i = (y * side + x) * 4
      const rgb: Rgb = [pixels[i], pixels[i + 1], pixels[i + 2]]
      const sum = sums[Math.floor(y / cell) * GRID + Math.floor(x / cell)]
      sum[0] += rgb[0]
      sum[1] += rgb[1]
      sum[2] += rgb[2]
      sum[3] += 1
      if (!isColour(rgb)) continue
      const [r, g, b] = rgb
      const high = Math.max(r, g, b)
      const low = Math.min(r, g, b)
      let hue = 0
      if (high === r) hue = ((g - b) / (high - low) + 6) % 6
      else if (high === g) hue = (b - r) / (high - low) + 2
      else hue = (r - g) / (high - low) + 4
      const bucket = buckets[Math.floor(hue * 2) % 12]
      const w = (high - low) / high
      bucket.weight += w
      bucket.rgb[0] += r * w
      bucket.rgb[1] += g * w
      bucket.rgb[2] += b * w
    }
  }
  const grid = sums.map(([r, g, b, n]) => {
    const rgb: Rgb = [r / n, g / n, b / n]
    return n && isColour(rgb) ? rgb : null
  })
  const palette = buckets
    .filter((b) => b.weight >= 2)
    .sort((a, b) => b.weight - a.weight)
    .slice(0, 5)
    .map((b) => b.rgb.map((v) => v / b.weight) as Rgb)
  return { grid, palette }
}

function toHsb([r, g, b]: Rgb): [number, number, number] {
  const high = Math.max(r, g, b)
  const low = Math.min(r, g, b)
  const d = high - low
  let h = 0
  if (d) {
    if (high === r) h = ((g - b) / d + 6) % 6
    else if (high === g) h = (b - r) / d + 2
    else h = (r - g) / d + 4
  }
  return [h / 6, high ? d / high : 0, high / 255]
}

function fromHsb(h: number, s: number, v: number): Rgb {
  const i = Math.floor(h * 6)
  const f = h * 6 - i
  const p = v * (1 - s)
  const q = v * (1 - f * s)
  const t = v * (1 - (1 - f) * s)
  const out = [
    [v, t, p],
    [q, v, p],
    [p, v, t],
    [p, q, v],
    [t, p, v],
    [v, p, q],
  ][((i % 6) + 6) % 6]
  return out.map((c) => c * 255) as Rgb
}

const clamp = (v: number, low: number, high: number) => Math.min(high, Math.max(low, v))

/** A cover's colour for a theme: the same hue, darker for Dark, paler for Light. */
export function tone(rgb: Rgb, theme: Theme): Rgb {
  const [h, s] = toHsb(rgb)
  return theme === 'dark' ? fromHsb(h, clamp(s, 0.5, 0.85), 0.4) : fromHsb(h, clamp(s * 0.45, 0.15, 0.32), 1)
}

export function hexToRgb(hex: string): Rgb {
  const h = hex.trim().replace('#', '')
  const full = h.length === 3 ? [...h].map((c) => c + c).join('') : h
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16)) as Rgb
}

const mixRgb = (a: Rgb, b: Rgb, amount: number) => a.map((v, i) => v + (b[i] - v) * amount) as Rgb

/** FNV-1a of a text: the same cover always looks the same. */
export function seedOf(text: string): number {
  let hash = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i)
    hash = Math.imul(hash, 0x01000193) >>> 0
  }
  return hash
}

/** A seeded random number from 0 to 1 (an LCG), one after another. */
export function seeded(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return state / 2 ** 32
  }
}

/** How strong scattered's faintest colours are, of the strength chosen. */
const WEAKEST = 0.6

export type Point = { x: number; y: number; rgb: Rgb; phase: number }

/** `count` of these colours, each as often as the others, in a random order. */
function shuffled(colours: Rgb[], count: number, rng: () => number): Rgb[] {
  const out = Array.from({ length: count }, (_, i) => colours[i % colours.length])
  for (let i = count - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1))
    ;[out[i], out[j]] = [out[j], out[i]]
  }
  return out
}

/** The 4×4 points of the glow, row by row from the top left (x and y from 0 to 1): the
 * theme's background where the cover has no colour. Scattered, every point is one of the
 * cover's colours, each as often as the others, some stronger than others. The four
 * inner ones are nudged a little, the same way each time for a cover. */
export function points(
  cover: CoverColours | null,
  style: BackdropStyle,
  theme: Theme,
  base: string,
  strength: number,
  key: string,
): Point[] {
  const rng = seeded(seedOf(key))
  const bg = hexToRgb(base)
  const scattered = style === 'random'
  const amount = clamp(strength, 0, 100) / 100
  const toned = (rgb: Rgb | null, share = 1) => (rgb ? mixRgb(bg, tone(rgb, theme), amount * share) : bg)
  const palette = cover?.palette ?? []
  const dealt = scattered && palette.length ? shuffled(palette, GRID * GRID, rng) : null
  const out: Point[] = []
  for (let row = 0; row < GRID; row++) {
    for (let col = 0; col < GRID; col++) {
      const inner = row > 0 && row < GRID - 1 && col > 0 && col < GRID - 1
      const nudge = () => (inner ? (rng() * 2 - 1) * 0.1 : 0)
      const at = row * GRID + col
      const rgb = dealt ? toned(dealt[at], WEAKEST + (1 - WEAKEST) * rng()) : toned(cover && palette.length ? cover.grid[at] : null)
      out.push({ x: col / (GRID - 1) + nudge(), y: row / (GRID - 1) + nudge(), rgb, phase: rng() * Math.PI * 2 })
    }
  }
  return out
}

/** Where a point is after `seconds` when the glow moves slowly: the inner ones drift a little. */
export function drifted(p: Point, index: number, seconds: number): { x: number; y: number } {
  const row = Math.floor(index / GRID)
  const col = index % GRID
  if (row === 0 || col === 0 || row === GRID - 1 || col === GRID - 1) return p
  const a = seconds * 0.25 + p.phase
  return { x: p.x + Math.sin(a) * 0.08, y: p.y + Math.cos(a * 0.9) * 0.08 }
}

/** The glow's pixels (RGBA, width×height): each pixel the points' colours, weighted by how
 * near they are (a smooth blend, as a mesh gradient's). */
export function paint(out: Uint8ClampedArray, width: number, height: number, at: { x: number; y: number }[], colours: Rgb[]) {
  for (let y = 0; y < height; y++) {
    const fy = y / (height - 1)
    for (let x = 0; x < width; x++) {
      const fx = x / (width - 1)
      let r = 0
      let g = 0
      let b = 0
      let total = 0
      for (let k = 0; k < at.length; k++) {
        const dx = fx - at[k].x
        const dy = fy - at[k].y
        const d2 = dx * dx + dy * dy
        const w = 1 / (d2 * d2 + 1e-6)
        r += colours[k][0] * w
        g += colours[k][1] * w
        b += colours[k][2] * w
        total += w
      }
      const i = (y * width + x) * 4
      out[i] = r / total
      out[i + 1] = g / total
      out[i + 2] = b / total
      out[i + 3] = 255
    }
  }
}

export { mixRgb, rgbToHex }
