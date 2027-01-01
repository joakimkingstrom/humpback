import { useSyncExternalStore } from 'react'
import { themeCss } from './compile'
import { checkTheme, type ThemeDefinition } from './definition'
import chart from './chart.json'
import pop from './pop.json'
import receiver from './receiver.json'

/**
 * The style: the app's look, beside light or dark. Soft is the app's own (nothing added); every
 * other one is a theme definition (definition.ts), the app's own (Pop) or the person's (uploaded,
 * kept on their account), turned into CSS by compile.ts and put on the page.
 */

export type StyleOption = { id: string; label: string; tip: string; author: string; own: boolean }

const SOFT: StyleOption = { id: 'soft', label: 'Soft', tip: 'Rounded and soft, the app’s own look', author: '', own: false }
// (The app's own themes go through the same check as anyone's. Chart and Receiver have a
// stylesheet of their own besides, for what the settings can't say: chart.css, receiver.css.)
const BUILT_IN: ThemeDefinition[] = [pop, chart, receiver].map((t) => checkTheme(t).theme!).filter(Boolean)
export const BUILT_IN_IDS = ['soft', ...BUILT_IN.map((t) => t.id)]

/** The chosen theme of the person's own, kept in this browser too: the page has it from its
 * first paint, before their account (and their themes) has loaded. */
const CACHE = 'style-theme'

let own: ThemeDefinition[] = []
let options: StyleOption[] = build()
let unstored = 'soft'
const listeners = new Set<() => void>()
const tell = () => listeners.forEach((l) => l())

function build(): StyleOption[] {
  const option = (t: ThemeDefinition, mine: boolean): StyleOption => ({
    id: t.id,
    label: t.name,
    tip: t.description ?? '',
    author: t.author ?? '',
    own: mine,
  })
  return [SOFT, ...BUILT_IN.map((t) => option(t, false)), ...own.map((t) => option(t, true))]
}

function stored(): string {
  try {
    const s = localStorage.getItem('style')
    return s && /^[a-z][a-z0-9-]{1,29}$/.test(s) ? s : unstored
  } catch {
    return unstored
  }
}

function cached(id: string): ThemeDefinition | null {
  try {
    const found = checkTheme(JSON.parse(localStorage.getItem(CACHE) ?? 'null')).theme
    return found?.id === id ? found : null
  } catch {
    return null
  }
}

/** The definition behind a style (null: Soft, or one that isn't known here). */
export function definitionOf(id: string): ThemeDefinition | null {
  return BUILT_IN.find((t) => t.id === id) ?? own.find((t) => t.id === id) ?? cached(id)
}

/** Put a style on the page: its CSS in a <style> of its own, and the marks its rules hang on. */
function apply(id: string, definition = definitionOf(id)) {
  if (typeof document === 'undefined') return
  const root = document.documentElement
  let sheet = document.getElementById('humpback-style')
  if (!definition) {
    delete root.dataset.style
    delete root.dataset.styled
    sheet?.remove()
    return
  }
  if (!sheet) {
    sheet = document.createElement('style')
    sheet.id = 'humpback-style'
    document.head.append(sheet)
  }
  // (textContent: the CSS compile.ts wrote, as text, never as markup.)
  sheet.textContent = themeCss(definition)
  root.dataset.style = definition.id
  root.dataset.styled = ''
}

function choose(id: string) {
  try {
    localStorage.setItem('style', id)
    const mine = own.find((t) => t.id === id)
    if (mine) localStorage.setItem(CACHE, JSON.stringify(mine))
    else localStorage.removeItem(CACHE)
  } catch {
    unstored = id
  }
  apply(id)
  tell()
}

/** The person's own themes (from their account), checked again here before any is used. */
export function setOwnThemes(themes: readonly unknown[]) {
  const checked = themes.flatMap((t) => checkTheme(t).theme ?? []).filter((t) => !BUILT_IN_IDS.includes(t.id))
  if (JSON.stringify(checked) === JSON.stringify(own)) return
  own = checked
  options = build()
  // (The one in use may have changed, or arrived.)
  const id = stored()
  const mine = own.find((t) => t.id === id)
  try {
    // (The account's list is the say: one no longer on it goes from here too.)
    if (mine) localStorage.setItem(CACHE, JSON.stringify(mine))
    else localStorage.removeItem(CACHE)
  } catch {
    // (Storage unavailable: it's applied for this page.)
  }
  apply(id)
  tell()
}

/** Try a definition on the page without choosing it (null: back to the chosen style). */
export function previewStyle(definition: ThemeDefinition | null) {
  if (definition) apply(definition.id, definition)
  else apply(stored())
}

// (At once, as the app loads: every page has it from its first paint, the TV window's too.)
apply(stored())

const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}

/** The style in use (kept in this browser, as the theme is), a way to change it, and the styles
 * there are to choose from. */
export function useStyle() {
  const style = useSyncExternalStore(subscribe, stored)
  const all = useSyncExternalStore(subscribe, () => options)
  // (One that isn't known here, a theme since removed say, shows as Soft.)
  const shown = all.some((o) => o.id === style) ? style : 'soft'
  return [shown, choose, all] as const
}
