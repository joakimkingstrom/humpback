import type { Schemas } from '../api/client'

/**
 * Themes as data (the format: docs/themes.md; the server's model: backend's schemas/themes.py).
 *
 * `checkTheme` is the app's own check of a theme file, before it's shown or saved: the same
 * rules as the server's, which checks it again before it keeps it. The examples in
 * themes/examples/ go through both (good ones pass, bad ones don't), so they agree. Nothing a
 * file holds is ever used as CSS: compile.ts writes the CSS from the checked numbers and
 * choices alone.
 */

export type ThemeDefinition = Schemas['ThemeDefinition']

export const THEME_FORMAT = 1
/** Bigger than any real theme: anything larger isn't one. */
export const MAX_THEME_BYTES = 16 * 1024

type Check = (value: unknown, at: string, problems: string[]) => void

const HEX = /^#[0-9a-fA-F]{6}$/
// (No control characters: the words are only ever shown as text.)
// eslint-disable-next-line no-control-regex
const PLAIN = /^[^\u0000-\u001f\u007f]*$/
const ID = /^[a-z][a-z0-9-]{1,29}$/
const COLOURS = ['text', 'muted', 'border', 'accent'] as const

const int =
  (min: number, max: number, step = 1): Check =>
  (v, at, problems) => {
    if (typeof v !== 'number' || !Number.isInteger(v)) problems.push(`${at} should be a whole number`)
    else if (v < min || v > max) problems.push(`${at} should be from ${min} to ${max}`)
    else if (v % step) problems.push(`${at} goes in steps of ${step}`)
  }
const num =
  (min: number, max: number): Check =>
  (v, at, problems) => {
    if (typeof v !== 'number' || !Number.isFinite(v)) problems.push(`${at} should be a number`)
    else if (v < min || v > max) problems.push(`${at} should be from ${min} to ${max}`)
  }
const oneOf =
  (...options: readonly (string | number)[]): Check =>
  (v, at, problems) => {
    if (!options.includes(v as string | number)) problems.push(`${at} should be one of ${options.map((o) => JSON.stringify(o)).join(', ')}`)
  }
const text =
  (max: number, pattern = PLAIN, min = 0): Check =>
  (v, at, problems) => {
    if (typeof v !== 'string') problems.push(`${at} should be text`)
    else if (v.length < min || v.length > max) problems.push(`${at} should be ${min ? `${min} to ` : 'at most '}${max} characters`)
    else if (!pattern.test(v))
      problems.push(
        `${at} isn’t allowed: ${pattern === HEX ? 'a colour is #rrggbb' : pattern === ID ? 'lower-case letters, digits, and dashes' : 'no control characters'}`,
      )
  }
const object =
  (
    fields: Record<string, { check: Check; required?: boolean }>,
    after?: (v: Record<string, unknown>, at: string, problems: string[]) => void,
  ): Check =>
  (v, at, problems) => {
    if (!v || typeof v !== 'object' || Array.isArray(v)) {
      problems.push(`${at || 'The theme'} should be an object ({ … })`)
      return
    }
    const o = v as Record<string, unknown>
    const before = problems.length
    for (const key of Object.keys(o)) if (!(key in fields)) problems.push(`${at ? `${at}.` : ''}${key} isn’t part of a theme`)
    for (const [key, f] of Object.entries(fields)) {
      const where = at ? `${at}.${key}` : key
      if (o[key] === undefined || o[key] === null) {
        if (f.required) problems.push(`${where} is missing`)
      } else f.check(o[key], where, problems)
    }
    // (The checks across fields, once each field is right.)
    if (after && problems.length === before) after(o, at, problems)
  }
const optional = (check: Check) => ({ check })
const required = (check: Check) => ({ check, required: true })

const palette = object(
  {
    bg: required(text(7, HEX)),
    surface: required(text(7, HEX)),
    surface_2: required(text(7, HEX)),
    border: required(text(7, HEX)),
    text: required(text(7, HEX)),
    muted: required(text(7, HEX)),
  },
  (p, at, problems) => {
    for (const over of ['bg', 'surface', 'surface_2'])
      if (contrast(p.text as string, p[over] as string) < 4.5)
        problems.push(`${at}: text on ${over} is too hard to read (it needs a contrast of 4.5)`)
    if (contrast(p.muted as string, p.bg as string) < 3) problems.push(`${at}: muted on bg is too hard to read (it needs a contrast of 3)`)
  },
)

const theme = object({
  format: required(oneOf(THEME_FORMAT)),
  id: required(text(30, ID, 2)),
  name: required(text(30, PLAIN, 1)),
  description: optional(text(140)),
  author: optional(text(60)),
  corners: optional(int(0, 24)),
  pills: optional(oneOf('square', 'round')),
  lines: optional(object({ width: required(int(1, 4)), colour: optional(oneOf(...COLOURS)) })),
  outlines: optional(object({ width: required(int(1, 3)), colour: optional(oneOf(...COLOURS)) })),
  shadows: optional(object({ offset: required(int(1, 12)), colour: optional(oneOf(...COLOURS)) })),
  lift: optional(int(0, 8)),
  buttons: optional(oneOf('solid', 'outlined')),
  toggles: optional(oneOf('filled')),
  pictures: optional(int(0, 4)),
  headings: optional(object({ weight: required(int(400, 900, 100)), tracking: optional(num(-0.08, 0.08)) })),
  colours: optional(object({ dark: optional(palette), light: optional(palette) })),
})

/** A theme, checked: the theme, or what's wrong with it (in words for the person). */
export function checkTheme(input: unknown): { theme: ThemeDefinition; problems?: never } | { theme?: never; problems: string[] } {
  const problems: string[] = []
  theme(input, '', problems)
  return problems.length ? { problems } : { theme: input as ThemeDefinition }
}

/** A theme file's text, read and checked (too big, not JSON, or not a theme: the problems). */
export function readTheme(file: string): ReturnType<typeof checkTheme> {
  if (new TextEncoder().encode(file).length > MAX_THEME_BYTES)
    return { problems: [`A theme is at most ${MAX_THEME_BYTES / 1024} KB: this isn’t one`] }
  let parsed: unknown
  try {
    parsed = JSON.parse(file)
  } catch {
    return { problems: ['This isn’t a theme file: it should be JSON (see the example)'] }
  }
  return checkTheme(parsed)
}

/** WCAG's contrast ratio between two #rrggbb colours (1 to 21). */
export function contrast(a: string, b: string): number {
  const luminance = (colour: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => {
      const c = parseInt(colour.slice(i, i + 2), 16) / 255
      return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    })
    return 0.2126 * r + 0.7152 * g + 0.0722 * b
  }
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (high + 0.05) / (low + 0.05)
}
