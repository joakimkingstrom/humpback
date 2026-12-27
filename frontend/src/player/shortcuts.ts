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
  | 'about'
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
  | 'soniverseNames'
  | 'soniverseTurn'
  | 'soniverseWhole'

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
  { id: 'queue', name: 'Queue', group: 'Showing', keys: 'Q' },
  { id: 'about', name: 'About', group: 'Showing', keys: 'I' },
  { id: 'lyrics', name: 'Lyrics', group: 'Showing', keys: 'L' },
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
  { id: 'soniverseNames', name: 'Artist names on or off', group: 'Soniverse', keys: 'A' },
  { id: 'soniverseTurn', name: 'Turn slowly, or stop', group: 'Soniverse', keys: 'T' },
  { id: 'soniverseWhole', name: 'Show the whole map', group: 'Soniverse', keys: '0' },
]

/** The soniverse's shortcuts: heard on every page, done by the soniverse's own (a window
 * event, `SONIVERSE_KEY`, with the shortcut's id). */
export const SONIVERSE_KEY = 'humpback:soniverse-key'

/** The key held to drag the soniverse around (instead of turning it), kept with the
 * shortcuts as `soniverseMove`. ⌘ on a Mac, Ctrl elsewhere, as they come. */
export type MoveKey = 'Meta' | 'Ctrl' | 'Alt'
export const MOVE_KEYS: MoveKey[] = ['Meta', 'Ctrl', 'Alt']
const ON_MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)
export const MOVE_KEY_AS_IT_COMES: MoveKey = ON_MAC ? 'Meta' : 'Ctrl'
export function moveKeyOf(changed: Record<string, string> | null | undefined): MoveKey {
  const k = changed?.soniverseMove
  return k && (MOVE_KEYS as string[]).includes(k) && (ON_MAC || k !== 'Meta') ? (k as MoveKey) : MOVE_KEY_AS_IT_COMES
}
/** The modifier keys as they're shown here: ⌘ and ⌥ on a Mac. */
export const showModifier = (k: MoveKey) => (ON_MAC ? { Meta: '⌘', Ctrl: 'Ctrl', Alt: '⌥' } : { Meta: 'Win', Ctrl: 'Ctrl', Alt: 'Alt' })[k]
export const MOVE_KEY_CHOICES: MoveKey[] = ON_MAC ? ['Meta', 'Alt', 'Ctrl'] : ['Ctrl', 'Alt']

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

/** Each shortcut's keys: the person's own where changed, else as they come. One whose keys the
 * person gave to another (before it was there) has none, until it's given some. */
export function keysOf(changed: Record<string, string> | null | undefined): Record<ShortcutId, string> {
  const own = new Set(SHORTCUTS.map((s) => changed?.[s.id]).filter(Boolean))
  return Object.fromEntries(SHORTCUTS.map((s) => [s.id, changed?.[s.id] ?? (own.has(s.keys) ? '' : s.keys)])) as Record<ShortcutId, string>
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
    moveKey: moveKeyOf(changed),
    /** The key held to drag the soniverse around. */
    setMoveKey: (next: MoveKey) => {
      const out: Record<string, string> = { ...changed, soniverseMove: next }
      if (next === MOVE_KEY_AS_IT_COMES) delete out.soniverseMove
      save.mutate({ shortcuts: out })
    },
    /** New keys for one; another that had them gets this one's old keys (a swap). */
    set: (id: ShortcutId, next: string) => {
      const other = shortcutFor(keys, next)
      const out: Record<string, string> = { ...changed, [id]: next }
      // (Nothing to swap with: the other goes back to the keys it came with.)
      if (other && other !== id) out[other] = keys[id] || SHORTCUTS.find((s) => s.id === other)!.keys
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
