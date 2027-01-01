/**
 * The accent colour, chosen per user. From one colour we derive what the theme needs:
 * a stronger shade for hovers, the text colour on top of it, and a chart colour that
 * keeps at least 3:1 contrast against the theme's surface (checked here, not eyeballed).
 */
export type Rgb = [number, number, number]
export type Theme = 'dark' | 'light'

/** The brand's teal (Sonar); a user without a choice keeps the stylesheet's values. */
export const BRAND = '#4fd1c5'
/** The accent of the app's styles that have one of their own (as in their stylesheets): it takes
 * the brand's place for a user without a choice, who can then choose the brand's teal too. */
const STYLE_ACCENTS: Record<string, Record<Theme, string>> = {
  chart: { dark: '#ef86bd', light: '#a01f6c' },
  receiver: { dark: '#ff8163', light: '#a8300f' },
}
export const styleAccent = (style: string | undefined, theme: Theme): string | null =>
  style !== undefined && Object.hasOwn(STYLE_ACCENTS, style) ? STYLE_ACCENTS[style][theme] : null
const SURFACE: Record<Theme, string> = { dark: '#11263a', light: '#ffffff' }
const INK = { dark: '#0b1c2c', light: '#ffffff' }
const MIN_CONTRAST = 3

export const PRESETS: [string, string][] = [
  ['Sonar', BRAND],
  ['Krill', '#ff7a5c'],
  ['Amber', '#f2ad45'],
  ['Red', '#e5484d'],
  ['Pink', '#e93d82'],
  ['Purple', '#8e4ec6'],
  ['Blue', '#3e63dd'],
  ['Sky', '#0090ff'],
  ['Green', '#30a46c'],
]

function hexToRgb(hex: string): Rgb {
  const h = hex.replace('#', '')
  const full = h.length === 3 ? [...h].map((c) => c + c).join('') : h
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16)) as Rgb
}

export function rgbToHex([r, g, b]: Rgb): string {
  return `#${[r, g, b]
    .map((v) =>
      Math.round(Math.min(255, Math.max(0, v)))
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`
}

export function mix(a: string, b: string, amount: number): string {
  const x = hexToRgb(a)
  const y = hexToRgb(b)
  return rgbToHex(x.map((v, i) => v + (y[i] - v) * amount) as Rgb)
}

function luminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** WCAG contrast ratio between two colours. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

/** Nudge a colour towards white (dark theme) or black (light theme) until it reaches 3:1. */
function legible(color: string, theme: Theme): string {
  const target = theme === 'dark' ? '#ffffff' : '#000000'
  let out = color
  for (let step = 1; step <= 20 && contrast(out, SURFACE[theme]) < MIN_CONTRAST; step++) {
    out = mix(color, target, step * 0.05)
  }
  return out
}

// --- how bright and how colourful a cover's accent may be ----------------------------------------

/** A colour as OKLCH: lightness (0–1), chroma (how colourful, 0 to about 0.37) and hue (an angle).
 * Lightness and chroma follow how bright and how colourful it looks, so limits on them hold for
 * every hue alike. */
export type Lch = [number, number, number]
const toLinear = (v: number) => {
  const c = v / 255
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}
const fromLinear = (c: number) => 255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055)

export function toLch(hex: string): Lch {
  const [r, g, b] = hexToRgb(hex).map(toLinear)
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, Math.hypot(a, bb), Math.atan2(bb, a)]
}

/** Back to sRGB (0–255 a channel), or null when a screen can't show it. */
function fromLch([lightness, chroma, hue]: Lch): Rgb | null {
  const a = chroma * Math.cos(hue)
  const b = chroma * Math.sin(hue)
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3
  const rgb = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]
  if (rgb.some((c) => c < -0.0005 || c > 1.0005)) return null
  return rgb.map((c) => fromLinear(Math.min(1, Math.max(0, c)))) as Rgb
}

/**
 * How bright and how colourful a cover's accent may be in each theme (OKLCH). Dark themes (Dark,
 * Black) want it light enough to stand out and no brighter than the brand's teal by much; light
 * ones (Light, White) want it deep enough to read on white. Neither lets it be much more
 * colourful than the presets: a neon cover gives its hue, not its glare.
 */
export const COVER_LIMITS: Record<Theme, { lightness: [number, number]; chroma: number }> = {
  dark: { lightness: [0.7, 0.82], chroma: 0.15 },
  light: { lightness: [0.48, 0.6], chroma: 0.14 },
}

/** A cover's colour, kept to what looks right as the theme's accent: its hue, within the theme's
 * lightness and no more colourful than it allows (less, where a screen can't show that much). */
export function coverAccent(color: string, theme: Theme): string {
  const [lightness, chroma, hue] = toLch(color)
  const limits = COVER_LIMITS[theme]
  const l = Math.min(limits.lightness[1], Math.max(limits.lightness[0], lightness))
  const c = Math.min(limits.chroma, chroma)
  let rgb = fromLch([l, c, hue])
  if (!rgb) {
    // As colourful as a screen can show, at that lightness and hue.
    let [lo, hi] = [0, c]
    for (let step = 0; step < 16; step++) {
      const mid = (lo + hi) / 2
      if (fromLch([l, mid, hue])) lo = mid
      else hi = mid
    }
    rgb = fromLch([l, lo, hue])
  }
  return rgbToHex(rgb ?? hexToRgb(color))
}

export function accentTokens(color: string, theme: Theme): Record<string, string> {
  const accent = legible(color.toLowerCase(), theme)
  const strong = theme === 'dark' ? mix(accent, '#ffffff', 0.18) : mix(accent, '#000000', 0.15)
  const onAccent = contrast(accent, INK.dark) >= contrast(accent, INK.light) ? INK.dark : INK.light
  return {
    '--color-accent': accent,
    '--color-accent-strong': strong,
    '--color-on-accent': onAccent,
    '--color-chart': accent,
  }
}

/** Apply (or, with null, remove) a user's accent colour for the current theme. */
export function applyAccent(color: string | null | undefined, theme: Theme, root = document.documentElement) {
  const names = ['--color-accent', '--color-accent-strong', '--color-on-accent', '--color-chart']
  if (!color || (color.toLowerCase() === BRAND && !styleAccent(root.dataset.style, theme))) {
    names.forEach((n) => root.style.removeProperty(n))
    return
  }
  for (const [name, value] of Object.entries(accentTokens(color, theme))) root.style.setProperty(name, value)
}

// --- the accent from what's playing ("Current track") ------------------------------------------

let settling = 0
let shownTheme: Theme | null = null

/** The accent from the cover playing (with `cover`), or else the user's own. The change glides
 * (the variables are registered as colours in index.css). */
export function applyAppColours(accent: string | null | undefined, cover: string | null, theme: Theme, root = document.documentElement) {
  window.clearTimeout(settling)
  // A new theme is there at once: the glide is for one cover's colours to the next.
  if (shownTheme !== null && shownTheme !== theme) {
    root.classList.add('theme-now')
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('theme-now')))
  }
  shownTheme = theme
  if (!cover) {
    applyAccent(accent, theme, root)
    // (Glides back to them too, then theme changes are instant again.)
    if (root.classList.contains('cover-colours')) settling = window.setTimeout(() => root.classList.remove('cover-colours'), 2600)
    return
  }
  root.classList.add('cover-colours')
  for (const [name, value] of Object.entries(accentTokens(coverAccent(cover, theme), theme))) root.style.setProperty(name, value)
}
