import type { KeyboardEvent as ReactKeyboardEvent } from 'react'
import { useMe, useSetPreferences } from '../api/hooks'

/**
 * Keyboard shortcuts: every one the site has, in one place (what it does, its key as it
 * comes), and each person's own changes (saved to the account). A key is written as it's
 * pressed: "Space", "N", "Shift+ArrowRight", "+"; two in a row as "G H" (G, then H).
 */

export type ShortcutId =
  | 'playPause'
  | 'next'
  | 'previous'
  | 'forward'
  | 'back'
  | 'volumeUp'
  | 'volumeDown'
  | 'mute'
  | 'shuffle'
  | 'repeat'
  | 'queue'
  | 'lyrics'
  | 'nowPlaying'
  | 'karaoke'
  | 'search'
  | 'home'
  | 'albums'
  | 'artists'
  | 'radios'
  | 'settings'
  | 'stepPrevious'
  | 'stepNext'

export type Shortcut = { id: ShortcutId; name: string; group: string; keys: string }

export const SHORTCUTS: Shortcut[] = [
  { id: 'playPause', name: 'Play or pause', group: 'Playing', keys: 'Space' },
  { id: 'next', name: 'Next track', group: 'Playing', keys: 'N' },
  { id: 'previous', name: 'Previous track (or back to its start)', group: 'Playing', keys: 'P' },
  { id: 'forward', name: '10 seconds on', group: 'Playing', keys: 'Shift+ArrowRight' },
  { id: 'back', name: '10 seconds back', group: 'Playing', keys: 'Shift+ArrowLeft' },
  { id: 'volumeUp', name: 'Louder', group: 'Playing', keys: '+' },
  { id: 'volumeDown', name: 'Quieter', group: 'Playing', keys: '-' },
  { id: 'mute', name: 'Mute, or unmute', group: 'Playing', keys: 'M' },
  { id: 'shuffle', name: 'Shuffle on or off', group: 'Playing', keys: 'S' },
  { id: 'repeat', name: 'Repeat: all, this track, off', group: 'Playing', keys: 'R' },
  { id: 'queue', name: 'The queue (beside the page)', group: 'Showing', keys: 'Q' },
  { id: 'lyrics', name: 'The lyrics (beside the page)', group: 'Showing', keys: 'L' },
  { id: 'nowPlaying', name: 'Now playing, full screen', group: 'Showing', keys: 'O' },
  { id: 'karaoke', name: 'Karaoke', group: 'Showing', keys: 'K' },
  { id: 'search', name: 'Search', group: 'Going', keys: '/' },
  { id: 'home', name: 'Home', group: 'Going', keys: 'G H' },
  { id: 'albums', name: 'Albums', group: 'Going', keys: 'G A' },
  { id: 'artists', name: 'Artists', group: 'Going', keys: 'G T' },
  { id: 'radios', name: 'Radios', group: 'Going', keys: 'G R' },
  { id: 'settings', name: 'Settings', group: 'Going', keys: 'G S' },
  { id: 'stepPrevious', name: 'Previous artist or album', group: 'Going', keys: ',' },
  { id: 'stepNext', name: 'Next artist or album', group: 'Going', keys: '.' },
]

/** Keys the site uses elsewhere, which can't be a shortcut (they'd fight). */
export const TAKEN = new Set(['Escape', 'Enter', 'Tab', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'F'])

const MODIFIER_KEYS = new Set(['Shift', 'Control', 'Alt', 'Meta', 'CapsLock'])

/** A key press as it's written ("Shift+ArrowRight", "N", "+"); null for a modifier alone. */
export function comboOf(e: Pick<KeyboardEvent | ReactKeyboardEvent, 'key' | 'shiftKey' | 'ctrlKey' | 'altKey' | 'metaKey'>): string | null {
  if (MODIFIER_KEYS.has(e.key)) return null
  const letter = /^[a-z]$/i.test(e.key)
  const named = e.key.length > 1
  const key = e.key === ' ' ? 'Space' : letter ? e.key.toUpperCase() : e.key
  const mods = [
    e.ctrlKey && 'Ctrl',
    e.altKey && 'Alt',
    e.metaKey && 'Meta',
    e.shiftKey && (letter || named || e.key === ' ') && 'Shift',
  ].filter(Boolean)
  return [...mods, key].join('+')
}

const NAMES: Record<string, string> = {
  ArrowRight: '→',
  ArrowLeft: '←',
  ArrowUp: '↑',
  ArrowDown: '↓',
  Space: 'Space',
  Meta: '⌘',
  Ctrl: 'Ctrl',
  Alt: 'Alt',
  Shift: 'Shift',
}

/** How keys are shown: "Shift + →", "G then H". */
export function showKeys(keys: string): string {
  return keys
    .split(' ')
    .map((combo) =>
      combo
        .split('+')
        .map((k, i, all) => (k === '' && i === all.length - 1 ? '+' : (NAMES[k] ?? k)))
        .filter((k) => k !== '')
        .join(' + '),
    )
    .join(' then ')
}

/** Each shortcut's keys: the person's own where changed, else as they come. */
export function keysOf(changed: Record<string, string> | null | undefined): Record<ShortcutId, string> {
  return Object.fromEntries(SHORTCUTS.map((s) => [s.id, changed?.[s.id] ?? s.keys])) as Record<ShortcutId, string>
}

/** The shortcut these keys belong to (pressed so far: one combo, or two in a row). */
export function shortcutFor(keys: Record<ShortcutId, string>, pressed: string): ShortcutId | null {
  return (Object.keys(keys) as ShortcutId[]).find((id) => keys[id] === pressed) ?? null
}

/** Whether a first key starts a two-key shortcut (G, waiting for H). */
export function startsOne(keys: Record<ShortcutId, string>, first: string): boolean {
  return Object.values(keys).some((k) => k.startsWith(`${first} `))
}

export function useShortcuts() {
  const changed = useMe().data?.preferences?.shortcuts ?? {}
  const save = useSetPreferences()
  const keys = keysOf(changed)
  return {
    keys,
    changed,
    /** New keys for one; another that had them gets this one's old keys (a swap). */
    set: (id: ShortcutId, next: string) => {
      const other = shortcutFor(keys, next)
      const out: Record<string, string> = { ...changed, [id]: next }
      if (other && other !== id) out[other] = keys[id]
      for (const s of SHORTCUTS) if (out[s.id] === s.keys) delete out[s.id]
      save.mutate({ shortcuts: out })
      return other && other !== id ? other : null
    },
    reset: (id?: ShortcutId) => {
      if (!id) return save.mutate({ shortcuts: {} })
      const out = { ...changed }
      delete out[id]
      save.mutate({ shortcuts: out })
    },
  }
}
