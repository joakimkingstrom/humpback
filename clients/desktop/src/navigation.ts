/**
 * Going back, forward and reloading in the app's window, the way a browser does: what the menu's
 * Reload does, whether a two-finger swipe goes back and forward, and keeping the connect screen
 * out of the window's history.
 */

import type { Handled } from './bridge'

/** What Reload does: ask Play (it reloads keeping the music going), or reload the page as a
 * browser would (the connect screen, or a Play from before it could). */
export function reloadAction(playHandlesIt: boolean, fully: boolean): 'play' | 'reload' | 'reload-ignoring-cache' {
  if (playHandlesIt) return 'play'
  return fully ? 'reload-ignoring-cache' : 'reload'
}

/** macOS's Trackpad → More Gestures → Swipe between pages: whether two fingers sideways go back
 * and forward. `read` gives the setting as text: "1", "0", or "" when it's never been changed
 * (on, as macOS comes). Elsewhere there's no such setting, and it's on (as in Chrome). */
export function twoFingerSwipe(platform: string, read: () => string): boolean {
  if (platform !== 'darwin') return true
  const value = read().trim()
  return value === '' || value === '1'
}

/** A three-finger swipe (macOS sends it to the window): which way it goes. Fingers moving right
 * turn back a page, as in Safari. */
export function swipeTo(direction: string): 'back' | 'forward' | null {
  if (direction === 'right') return 'back'
  if (direction === 'left') return 'forward'
  return null
}

/** Play has loaded after the connect screen: the connect screen leaves the history, so Back
 * on Play's first page doesn't go to it. */
export function shouldClearHistory(entries: string[], current: string, onServer: (url: string) => boolean): boolean {
  return onServer(current) && entries.some((url) => url.startsWith('file:'))
}

/** What Play does itself: Reload, (3) drawing the title bar, and (8) opening public links. */
export type { Handled }

/** What Play hears it handles: only what the app knows of. */
export function handledFrom(sent: unknown): Set<Handled> {
  const known: Handled[] = ['reload', 'titlebar', 'undo-rating', 'shared']
  return new Set(Array.isArray(sent) ? known.filter((what) => sent.includes(what)) : [])
}
