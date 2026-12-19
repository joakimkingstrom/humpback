import type { Schemas } from '../api/client'

/** The soniverse's colours and its artists as the map draws them (Library → Soniverse). */

const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v))
export type Rgb = [number, number, number]

export function oklab(L: number, a: number, b: number): Rgb {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3
  const lin = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
  return lin.map((x) => {
    const v = clamp(x, 0, 1)
    return Math.round(255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055))
  }) as Rgb
}
const oklch = (L: number, C: number, h: number) => oklab(L, C * Math.cos((h * Math.PI) / 180), C * Math.sin((h * Math.PI) / 180))
export const css = (c: Rgb, a = 1) => `rgb(${c[0]} ${c[1]} ${c[2]} / ${a})`

/** The eight broad genres and Other, in the server's order (humpback.soniverse.GENRES). */
const GENRE_LOOKS: { key: string; name: string; h: number | null }[] = [
  { key: 'rock', name: 'Rock', h: 36 },
  { key: 'pop', name: 'Pop', h: 350 },
  { key: 'electronic', name: 'Electronic', h: 222 },
  { key: 'hiphop', name: 'Hip hop', h: 302 },
  { key: 'funk', name: 'Funk & soul', h: 178 },
  { key: 'jazz', name: 'Jazz', h: 80 },
  { key: 'classical', name: 'Classical', h: 256 },
  { key: 'folk', name: 'Folk & country', h: 135 },
  { key: 'other', name: 'Other', h: null },
]

export type Genre = {
  key: string
  name: string
  h: number | null
  /** How far apart its styles' shades are, 1 to 2: wider the bigger its share of the library. */
  spread: number
  /** Its styles, the most artists first (the first six have shades of their own). */
  styles: string[]
  count: number
}

export type MapArtist = {
  key: number
  name: string
  tracks: number
  gi: number
  si: number
  style: string | null
  p3: [number, number, number]
  p2: [number, number]
  t3: number
  t2: number
  /** Who they sound most like, as places in the list, the nearest first. */
  near: number[]
  // (Their style's hue as a direction, for mixing colours in the density field.)
  ha: number
  hb: number
}

// Each style's shade of its genre: a step of hue, lightness and strength, wider the bigger
// the genre is (spread), so a big cluster shows its subgenres.
const HUE_OFF = [0, -18, 18, -9, 9, -26]
const L_OFF = [0, 0.07, -0.07, -0.12, 0.11, 0.03]
const C_OFF = [0, -0.03, 0.02, 0.03, -0.04, 0.01]
const styleHue = (g: Genre, si: number) => (g.h ?? 0) + HUE_OFF[si] * Math.min(g.spread, 1.5)

export function styleColour(g: Genre, si: number, black: boolean): Rgb {
  const dl = L_OFF[si] * g.spread
  if (g.h === null) return oklch((black ? 0.7 : 0.6) + dl * 0.6, 0.025, 250 + HUE_OFF[si])
  return oklch((black ? 0.76 : 0.55) + dl, 0.17 + C_OFF[si] * g.spread, styleHue(g, si))
}

/** Density: the style's colour, paler where spread out (t = 0) and deeper where crowded (t = 1). */
export const densL = (t: number, black: boolean) => (black ? 0.8 - 0.28 * t : 0.85 - 0.4 * t)
export const densC = (t: number) => 0.12 + 0.07 * t
export function densColour(g: Genre, si: number, t: number, black: boolean): Rgb {
  if (g.h === null) return oklch(densL(t, black), 0.015, 250)
  return oklch(densL(t, black) + L_OFF[si] * g.spread * 0.35, densC(t) + 0.02, styleHue(g, si))
}

/** The server's places are mostly within 1 of the middle; the map draws them half as big again. */
const WORLD = 1.5

/** The map's artists and genres, from what the server sends. */
export function prepare(data: Schemas['SoniverseOut']): { artists: MapArtist[]; genres: Genre[] } {
  const list = data.artists ?? []
  const index = new Map(list.map((a, i) => [a.key, i]))
  const genres: Genre[] = GENRE_LOOKS.map((g) => ({ ...g, spread: 1, styles: [], count: 0 }))
  const gIndex = new Map(genres.map((g, i) => [g.key, i]))
  const styleCounts = genres.map(() => new Map<string, number>())
  for (const a of list) {
    const gi = gIndex.get(a.genre) ?? genres.length - 1
    genres[gi].count++
    if (a.style) styleCounts[gi].set(a.style, (styleCounts[gi].get(a.style) ?? 0) + 1)
  }
  genres.forEach((g, gi) => {
    g.styles = [...styleCounts[gi].entries()].sort((x, y) => y[1] - x[1] || x[0].localeCompare(y[0])).map(([s]) => s)
    g.spread = list.length ? clamp(g.count / list.length / 0.08, 1, 2) : 1
  })
  const artists = list.map((a): MapArtist => {
    const gi = gIndex.get(a.genre) ?? genres.length - 1
    const g = genres[gi]
    const rank = a.style ? g.styles.indexOf(a.style) : 0
    const si = rank < 0 ? 0 : rank % HUE_OFF.length
    const h = g.h === null ? null : (styleHue(g, si) * Math.PI) / 180
    return {
      key: a.key,
      name: a.name,
      tracks: a.tracks,
      gi,
      si,
      style: a.style ?? null,
      p3: [a.p3[0] * WORLD, a.p3[1] * WORLD, a.p3[2] * WORLD],
      p2: [a.p2[0] * WORLD, a.p2[1] * WORLD],
      t3: a.crowd3,
      t2: a.crowd2,
      near: (a.near ?? []).map((k) => index.get(k)).filter((i): i is number => i !== undefined),
      ha: h === null ? 0 : Math.cos(h),
      hb: h === null ? 0 : Math.sin(h),
    }
  })
  return { artists, genres }
}
