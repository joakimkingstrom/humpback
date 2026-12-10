/**
 * The accent colour, chosen per user. From one colour we derive what the theme needs:
 * a stronger shade for hovers, the text colour on top of it, and a chart colour that
 * keeps at least 3:1 contrast against the theme's surface (checked here, not eyeballed).
 */
export type Rgb = [number, number, number]
export type Theme = 'dark' | 'light'

/** The brand's teal (Sonar); a user without a choice keeps the stylesheet's values. */
export const BRAND = '#4fd1c5'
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
  if (!color || color.toLowerCase() === BRAND) {
    names.forEach((n) => root.style.removeProperty(n))
    return
  }
  for (const [name, value] of Object.entries(accentTokens(color, theme))) root.style.setProperty(name, value)
}

// --- colours from what's playing --------------------------------------------------------------

const BASE: Record<Theme, Record<string, string>> = {
  dark: { '--color-bg': '#0b1c2c', '--color-surface': '#11263a', '--color-surface-2': '#193349', '--color-border': '#264559' },
  light: { '--color-bg': '#eaf4f4', '--color-surface': '#ffffff', '--color-surface-2': '#dcebeb', '--color-border': '#c3d8d9' },
}
// How much of the cover's colour each surface takes: a tint, the text stays as readable.
const TINT: Record<Theme, Record<string, number>> = {
  dark: { '--color-bg': 0.1, '--color-surface': 0.12, '--color-surface-2': 0.14, '--color-border': 0.18 },
  light: { '--color-bg': 0.08, '--color-surface': 0.05, '--color-surface-2': 0.1, '--color-border': 0.16 },
}
const TINTED = Object.keys(BASE.dark)

/** The whole app's colours from a cover's main colour: the accent (made readable), and the
 * background and surfaces tinted with it. */
export function coverTokens(color: string, theme: Theme): Record<string, string> {
  const out = accentTokens(color, theme)
  for (const name of TINTED) out[name] = mix(BASE[theme][name], color, TINT[theme][name])
  return out
}

let settling = 0
let shownTheme: Theme | null = null

/** Colours from the cover playing (with `cover`), or else the user's accent and the theme's
 * own surfaces. The change glides (the variables are registered as colours in index.css). */
export function applyAppColours(accent: string | null | undefined, cover: string | null, theme: Theme, root = document.documentElement) {
  window.clearTimeout(settling)
  // A new theme is there at once: the glide is for one cover's colours to the next.
  if (shownTheme !== null && shownTheme !== theme) {
    root.classList.add('theme-now')
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('theme-now')))
  }
  shownTheme = theme
  if (!cover) {
    TINTED.forEach((n) => root.style.removeProperty(n))
    applyAccent(accent, theme, root)
    // (Glides back to them too, then theme changes are instant again.)
    if (root.classList.contains('cover-colours')) settling = window.setTimeout(() => root.classList.remove('cover-colours'), 2600)
    return
  }
  root.classList.add('cover-colours')
  for (const [name, value] of Object.entries(coverTokens(cover, theme))) root.style.setProperty(name, value)
}
