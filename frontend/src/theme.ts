import { useEffect, useState, useSyncExternalStore } from 'react'

/** Light or dark: the colours the page is drawn in (index.css's tokens). */
export type Theme = 'dark' | 'light'
/** The themes: Dark and Light glow with the colours of the cover playing (ThemeBackdrop);
 * Black and White are the same colours, plain. */
export type ThemeName = 'dark' | 'light' | 'black' | 'white'
/** What the person chose: a theme, or the system's (Dark or Light, following the device). */
export type ThemeChoice = ThemeName | 'system'

const NAMES: readonly string[] = ['dark', 'light', 'black', 'white', 'system']
/** Light or dark, for a theme. */
export const toneOf = (name: ThemeName): Theme => (name === 'light' || name === 'white' ? 'light' : 'dark')
/** Whether a theme glows with the cover's colours. */
export const glows = (name: ThemeName) => name === 'dark' || name === 'light'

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
    return stored && NAMES.includes(stored) ? (stored as ThemeChoice) : unstored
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
  const name = first === 'system' ? systemTheme() : first
  document.documentElement.dataset.theme = toneOf(name)
  document.documentElement.dataset.themeName = name
}

/** Light or dark (the tone the theme in use is drawn in), a way to change the choice (kept in
 * this browser, and the same everywhere it's used), the choice, and the theme in use. "System"
 * follows the device's light or dark mode, also as it changes, with Light and Dark. */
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
  const name: ThemeName = choice === 'system' ? system : choice
  const theme = toneOf(name)
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.documentElement.dataset.themeName = name
  }, [theme, name])
  return [theme, choose, choice, name] as const
}

// --- the style: the app's look, beside light or dark (themes/styles.ts) -----------------------

export { useStyle } from './themes/styles'
