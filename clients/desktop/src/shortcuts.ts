import type { Command } from './bridge'

/**
 * Shortcuts that work when the app isn't in front (the system's media keys already do, through
 * Play: play/pause, next and previous). Each one's yours to change or turn off.
 */

export const ACTIONS = ['play-pause', 'next', 'previous', 'moar', 'rate-1', 'rate-2', 'rate-3', 'rate-4', 'rate-5'] as const
export type Action = (typeof ACTIONS)[number]

/** Ctrl+Alt (⌘⌥ on a Mac) with a key: rarely taken by other apps. */
export const DEFAULT_SHORTCUTS: Record<Action, string | null> = {
  'play-pause': 'CommandOrControl+Alt+P',
  next: 'CommandOrControl+Alt+Right',
  previous: 'CommandOrControl+Alt+Left',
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
  'rate-1': 'Rate ★',
  'rate-2': 'Rate ★★',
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
export function toRegister(shortcuts: Record<Action, string | null>): [string, Action][] {
  const taken = new Set<string>()
  const out: [string, Action][] = []
  for (const action of ACTIONS) {
    const key = shortcuts[action]?.trim()
    if (!key || taken.has(key.toLowerCase())) continue
    taken.add(key.toLowerCase())
    out.push([key, action])
  }
  return out
}
