import type { Command } from './bridge'
import { sameKeys } from './keys'

/**
 * Shortcuts that work when the app isn't in front (the system's media keys already do, through
 * Play: play/pause, next and previous). Each one's yours to change or turn off.
 */

export const ACTIONS = ['play-pause', 'next', 'previous', 'moar', 'rate-1', 'rate-2', 'rate-3', 'rate-4', 'rate-5'] as const
export type Action = (typeof ACTIONS)[number]

/** Ctrl+Alt (⌘⌥ on a Mac) with a key: rarely taken by other apps. Play or pause, next and
 * previous have none at first: most keyboards have keys for them already (the media keys). */
export const DEFAULT_SHORTCUTS: Record<Action, string | null> = {
  'play-pause': null,
  next: null,
  previous: null,
  moar: 'CommandOrControl+Alt+M',
  'rate-1': 'CommandOrControl+Alt+1',
  'rate-2': 'CommandOrControl+Alt+2',
  'rate-3': 'CommandOrControl+Alt+3',
  'rate-4': 'CommandOrControl+Alt+4',
  'rate-5': 'CommandOrControl+Alt+5',
}

export const ACTION_NAMES: Record<Action, string> = {
  'play-pause': 'Play or pause',
  next: 'Next track',
  previous: 'Previous track',
  moar: 'MOAR!',
  // (With likes and dislikes: these two, and the other three do nothing.)
  'rate-1': 'Rate ★ or Dislike',
  'rate-2': 'Rate ★★ or Like',
  'rate-3': 'Rate ★★★',
  'rate-4': 'Rate ★★★★',
  'rate-5': 'Rate ★★★★★',
}

/** What a shortcut asks Play to do. */
export function commandFor(action: Action): Command {
  if (action.startsWith('rate-')) return { kind: 'rate', stars: Number(action.slice(5)) as 1 | 2 | 3 | 4 | 5 }
  return { kind: action as 'play-pause' | 'next' | 'previous' | 'moar' }
}

/** The shortcuts to register: the ones set, each key once (the first action keeps a key
 * that's been given twice). */
export function toRegister(shortcuts: Record<Action, string | null>, mac = false): [string, Action][] {
  const out: [string, Action][] = []
  for (const action of ACTIONS) {
    const key = shortcuts[action]?.trim()
    if (!key || out.some(([taken]) => sameKeys(taken, key, mac))) continue
    out.push([key, action])
  }
  return out
}

/** Give an action keys (null: none). Another action that had the same keys loses them: it's
 * named in `moved`, to say so. */
export function assign(
  shortcuts: Record<Action, string | null>,
  action: Action,
  keys: string | null,
  mac: boolean,
): { shortcuts: Record<Action, string | null>; moved: Action | null } {
  const next = { ...shortcuts, [action]: keys }
  let moved: Action | null = null
  if (keys)
    for (const other of ACTIONS) {
      const theirs = next[other]
      if (other !== action && theirs && sameKeys(theirs, keys, mac)) {
        next[other] = null
        moved = other
      }
    }
  return { shortcuts: next, moved }
}
