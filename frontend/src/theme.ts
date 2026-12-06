import { useEffect, useState, useSyncExternalStore } from 'react'

export type Theme = 'dark' | 'light'
/** What the person chose: a theme, or the system's (light or dark, following the device). */
export type ThemeChoice = Theme | 'system'

const LIGHT = '(prefers-color-scheme: light)'

function systemTheme(): Theme {
  return window.matchMedia?.(LIGHT).matches ? 'light' : 'dark'
}

// The choice, shared by everything that shows or changes it (the header's menu, the profile):
// this browser's storage, or what was last chosen when storage isn't available.
let unstored: ThemeChoice = 'dark'
const listeners = new Set<() => void>()

function chosen(): ThemeChoice {
  try {
    const stored = localStorage.getItem('theme')
    return stored === 'light' || stored === 'system' || stored === 'dark' ? stored : unstored
  } catch {
    return unstored
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

function choose(next: ThemeChoice) {
  try {
    localStorage.setItem('theme', next)
  } catch {
    // storage unavailable (private mode): kept for this page only
    unstored = next
  }
  listeners.forEach((listener) => listener())
}

// (At once, as the app loads, so a page in light doesn't flash dark before React's first effect.)
if (typeof document !== 'undefined') {
  const first = chosen()
  document.documentElement.dataset.theme = first === 'system' ? systemTheme() : first
}

/** The theme in use, the choice behind it, and a way to change the choice (kept in this
 * browser, and the same everywhere it's used). "System" follows the device's light or dark
 * mode, also as it changes. */
export function useTheme() {
  const choice = useSyncExternalStore(subscribe, chosen)
  const [system, setSystem] = useState<Theme>(systemTheme)
  useEffect(() => {
    const query = window.matchMedia?.(LIGHT)
    if (!query?.addEventListener) return
    const changed = () => setSystem(query.matches ? 'light' : 'dark')
    query.addEventListener('change', changed)
    return () => query.removeEventListener('change', changed)
  }, [])
  const theme: Theme = choice === 'system' ? system : choice
  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])
  return [theme, choose, choice] as const
}

// --- the style: the app's look, beside light or dark -------------------------------------------

/**
 * The styles. Soft is the app's own look; each other one is a set of rules in index.css on
 * `:root[data-style=<id>]`, over the same colours (the accent, light or dark, colours from what's
 * playing). To add one: a line here, its id in the backend's `Preferences.style`, and its rules.
 */
export const STYLES = [
  { id: 'soft', label: 'Soft', tip: 'Rounded and soft, the app’s own look' },
  { id: 'pop', label: 'Pop', tip: 'Bold borders, solid shadows and square corners, as plekstender.com has them' },
] as const
export type Style = (typeof STYLES)[number]['id']

const isStyle = (x: unknown): x is Style => STYLES.some((s) => s.id === x)
let unstoredStyle: Style = 'soft'
const styleListeners = new Set<() => void>()

function chosenStyle(): Style {
  try {
    const stored = localStorage.getItem('style')
    return isStyle(stored) ? stored : unstoredStyle
  } catch {
    return unstoredStyle
  }
}

/** Put the style on the page (Soft is the page as it is: no mark). */
function applyStyle(style: Style) {
  if (typeof document === 'undefined') return
  if (style === 'soft') delete document.documentElement.dataset.style
  else document.documentElement.dataset.style = style
}

function chooseStyle(next: Style) {
  if (!isStyle(next)) return
  try {
    localStorage.setItem('style', next)
  } catch {
    unstoredStyle = next
  }
  applyStyle(next)
  styleListeners.forEach((listener) => listener())
}

// (At once, as the app loads: every page has it from its first paint, the TV window's too.)
applyStyle(chosenStyle())

/** The style in use (kept in this browser, as the theme is), and a way to change it. */
export function useStyle() {
  const style = useSyncExternalStore((l) => {
    styleListeners.add(l)
    return () => {
      styleListeners.delete(l)
    }
  }, chosenStyle)
  return [style, chooseStyle] as const
}
