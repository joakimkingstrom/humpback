import { useEffect } from 'react'
import { useLocation } from 'react-router'

/**
 * Play mode and Explore (the app as it was): one app, one engine, one now-playing bar.
 *
 * Play's own pages are under /play. Album and artist pages (and their lists), Settings and the
 * profile are shown in whichever mode you're in, so a click in Play stays in Play; every other
 * page is Explore's.
 * Play mode is remembered while you're on those shared pages, and Explore's last page is
 * remembered for the way back.
 */

const MODE_KEY = 'plekstender-play-mode'
const BACK_KEY = 'plekstender-explore-path'
const SHARED = [/^\/library\/albums(\/\d+)?$/, /^\/library\/artists(\/\d+)?$/, /^\/library\/playlists(\/.*)?$/, /^\/settings(\/.*)?$/, /^\/profile$/]

export const isPlayPath = (path: string) => path === '/play' || path.startsWith('/play/')
export const isShared = (path: string) => SHARED.some((r) => r.test(path))

export function modeFor(path: string): 'play' | 'explore' {
  if (isPlayPath(path)) return 'play'
  if (isShared(path)) return localStorage.getItem(MODE_KEY) === '1' ? 'play' : 'explore'
  return 'explore'
}

/** The mode for this page; it also remembers it (and Explore's page, for the way back). */
export function usePlayMode(): boolean {
  const { pathname, search } = useLocation()
  const mode = modeFor(pathname)
  useEffect(() => {
    if (isPlayPath(pathname)) localStorage.setItem(MODE_KEY, '1')
    else if (!isShared(pathname)) localStorage.setItem(MODE_KEY, '0')
    if (mode === 'explore') localStorage.setItem(BACK_KEY, pathname + search)
  }, [pathname, search, mode])
  return mode === 'play'
}

/** Where "← Explore" goes: the last page there. */
export function explorePath(): string {
  const path = localStorage.getItem(BACK_KEY)
  return path && !isPlayPath(path) ? path : '/'
}

/** Leaving Play for a shared page shows it in Explore. */
export function leavePlay() {
  localStorage.setItem(MODE_KEY, '0')
}

/** Changing modes: what's on screen fades out, then the other mode fades in (`.mode-in`). */
export const MODE_FADE_MS = 200
export function switchMode(go: () => void) {
  const root = document.documentElement
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return go()
  root.classList.add('mode-out')
  window.setTimeout(() => {
    go()
    root.classList.remove('mode-out')
  }, MODE_FADE_MS)
}
