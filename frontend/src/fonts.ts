import type { Schemas } from './api/client'

/**
 * Fonts of the person's own choosing, for the app itself: one for headings (a page's and a
 * card's title), one for names and numbers (the display font) and one for everything else.
 * They're picked from the fonts offered here (Settings → Text logo fonts), whose files this
 * server has, so nobody's browser asks anyone else for them. Without a choice a part keeps
 * the app's own font, which also stays behind the chosen one in case its file can't be had.
 */
export type FontRole = 'heading' | 'display' | 'text'
export type FontChoices = Partial<Record<FontRole, string | null>>

export const FONT_ROLES: { role: FontRole; label: string; about: string; own: string; variable: string; behind: string }[] = [
  {
    role: 'heading',
    label: 'Headings',
    about: 'The titles of pages, sections, and cards.',
    own: 'Faculty Glyphic',
    variable: '--font-heading',
    behind: "'Faculty Glyphic', var(--font-display)",
  },
  {
    role: 'display',
    label: 'Names and numbers',
    about: 'Albums’ and artists’ names where they’re large, and the big numbers.',
    own: 'Bricolage Grotesque',
    variable: '--font-display',
    behind: "'Bricolage Grotesque', var(--font-sans)",
  },
  {
    role: 'text',
    label: 'Text',
    about: 'Everything else.',
    own: 'Your device’s own',
    variable: '--font-sans',
    behind: "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  },
]

const STYLE_ID = 'own-fonts'
const face = (role: FontRole) => `Humpback ${role}`
export const fontFileUrl = (family: string) => `/api/artwork/fonts/file?family=${encodeURIComponent(family)}`

/** The rules that load the chosen fonts' files (as written into the page). */
export function fontFaces(fonts: FontChoices | null | undefined): string {
  return FONT_ROLES.filter(({ role }) => fonts?.[role])
    .map(({ role }) => `@font-face { font-family: "${face(role)}"; src: url("${fontFileUrl(fonts![role]!)}"); font-display: swap; }`)
    .join('\n')
}

/** Put the chosen fonts in place (or, without any, take them away again). */
export function applyFonts(fonts: FontChoices | null | undefined, doc: Document = document) {
  const root = doc.documentElement
  for (const { role, variable, behind } of FONT_ROLES) {
    if (fonts?.[role]) root.style.setProperty(variable, `"${face(role)}", ${behind}`)
    else root.style.removeProperty(variable)
  }
  // (A chosen heading font may be asked for bolder than its one file: the browser thickens
  // it, which the app's own heading font is spared.)
  root.toggleAttribute('data-own-heading', Boolean(fonts?.heading))
  const css = fontFaces(fonts)
  let style = doc.getElementById(STYLE_ID)
  if (!css) return style?.remove()
  if (!style) {
    style = doc.createElement('style')
    style.id = STYLE_ID
    doc.head.append(style)
  }
  if (style.textContent !== css) style.textContent = css
}

export type StoredFonts = Schemas['Preferences']['fonts']
