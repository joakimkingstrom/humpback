import { useEffect } from 'react'
import { useLocation } from 'react-router'

/**
 * Play mode and Explore (the app as it was): one app, one engine, one now-playing bar.
 *
 * Play's own pages are under /play. Album and artist pages (and their lists), Settings, the
 * profile and Server stats are shown in whichever mode you're in, so a click in Play stays in
 * Play; every other page is Explore's.
 * Play mode is remembered while you're on those shared pages, and each mode's last page is
 * remembered for the way back to it.
 */

const MODE_KEY = 'humpback-play-mode'
const BACK_KEY = 'humpback-explore-path'
const PLAY_BACK_KEY = 'humpback-play-path'
const SHARED = [
  /^\/library\/albums(\/\d+)?$/,
  /^\/library\/artists(\/\d+)?$/,
  /^\/library\/playlists(\/.*)?$/,
  /^\/settings(\/.*)?$/,
  /^\/profile$/,
  /^\/server$/,
]

export const isPlayPath = (path: string) => path === '/play' || path.startsWith('/play/')
export const isShared = (path: string) => SHARED.some((r) => r.test(path))

export function modeFor(path: string): 'play' | 'explore' {
  if (isPlayPath(path)) return 'play'
  if (isShared(path)) return localStorage.getItem(MODE_KEY) === '1' ? 'play' : 'explore'
  return 'explore'
}

/** The mode for this page; it also remembers it (and the page, for the way back to it). */
export function usePlayMode(): boolean {
  const { pathname, search } = useLocation()
  const mode = modeFor(pathname)
  useEffect(() => {
    if (isPlayPath(pathname)) localStorage.setItem(MODE_KEY, '1')
    else if (!isShared(pathname)) localStorage.setItem(MODE_KEY, '0')
    localStorage.setItem(mode === 'explore' ? BACK_KEY : PLAY_BACK_KEY, pathname + search)
  }, [pathname, search, mode])
  return mode === 'play'
}

/** Where Play's Explore button goes: the last page there. */
export function explorePath(): string {
  const path = localStorage.getItem(BACK_KEY)
  return path && !isPlayPath(path) ? path : '/'
}

/** Where the way into Play goes: the last page there (shown in Play, a shared one too), else
 * its home. */
export function enterPlay(): string {
  const path = localStorage.getItem(PLAY_BACK_KEY)
  if (!path || !(isPlayPath(path.split('?')[0]) || isShared(path.split('?')[0]))) return '/play'
  localStorage.setItem(MODE_KEY, '1')
  return path
}

/** Leaving Play for a shared page shows it in Explore. */
export function leavePlay() {
  localStorage.setItem(MODE_KEY, '0')
}

/** Changing modes: what's on screen fades out, then the other mode fades in (`.mode-in`). */
const MODE_FADE_MS = 200
export function switchMode(go: () => void) {
  const root = document.documentElement
  if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return go()
  root.classList.add('mode-out')
  window.setTimeout(() => {
    go()
    root.classList.remove('mode-out')
  }, MODE_FADE_MS)
}
