import { mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs'
import { dirname } from 'node:path'
import type { MiniLook } from './bridge'
import { DEFAULT_SHORTCUTS, type Action } from './shortcuts'

/** The app's own settings, kept in a file in its data folder (Play's are on your server). */
export type Settings = {
  /** Your server (its origin), or null before the first start's question. */
  server: string | null
  /** Where the window was, to open there again. */
  bounds: { x?: number; y?: number; width: number; height: number; maximised: boolean }
  /** The mini window: where it was, and how it is (miniWindow.ts). */
  mini: { x?: number; y?: number; width: number; height: number } & MiniLook
  notifications: {
    /** A track starts: its cover, title and artist. */
    track: boolean
    /** The music's paused. */
    paused: boolean
  }
  /** Shortcuts that work when the app isn't in front (Electron's accelerators; null: none). */
  shortcuts: Record<Action, string | null>
  /** Closing the window keeps the music playing, in the tray (or the Dock). */
  keepPlaying: boolean
  /** Looks for a newer version every few hours, and fetches it to install on quitting. */
  updates: boolean
}

export const DEFAULTS: Settings = {
  server: null,
  bounds: { width: 1440, height: 900, maximised: false },
  mini: { width: 340, height: 624, frame: false, onTop: true },
  notifications: { track: true, paused: false },
  shortcuts: DEFAULT_SHORTCUTS,
  keepPlaying: true,
  updates: true,
}

/** The settings in `file`, with the defaults for what's missing (or all of them, if it's not
 * there or can't be read). */
export function loadSettings(file: string): Settings {
  let saved: Partial<Settings> = {}
  try {
    const parsed: unknown = JSON.parse(readFileSync(file, 'utf8'))
    if (parsed && typeof parsed === 'object') saved = parsed as Partial<Settings>
  } catch {
    // (None yet, or not readable: the defaults.)
  }
  return {
    server: typeof saved.server === 'string' ? saved.server : null,
    bounds: { ...DEFAULTS.bounds, ...saved.bounds },
    mini: { ...DEFAULTS.mini, ...saved.mini },
    notifications: { ...DEFAULTS.notifications, ...saved.notifications },
    shortcuts: { ...DEFAULTS.shortcuts, ...saved.shortcuts },
    keepPlaying: typeof saved.keepPlaying === 'boolean' ? saved.keepPlaying : DEFAULTS.keepPlaying,
    updates: typeof saved.updates === 'boolean' ? saved.updates : DEFAULTS.updates,
  }
}

/** Save them: written beside the file and moved over it, so a crash mid-write loses nothing. */
export function saveSettings(file: string, settings: Settings) {
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(`${file}.new`, JSON.stringify(settings, null, 2))
  renameSync(`${file}.new`, file)
}

type Rect = { x: number; y: number; width: number; height: number }

/** The window's saved place, if some of it is still on a screen (a monitor unplugged since
 * leaves it off them all: then the system places it). */
export function onScreen<B extends { x?: number; y?: number; width: number; height: number }>(bounds: B, screens: Rect[]): B {
  const { x, y } = bounds
  if (x === undefined || y === undefined) return bounds
  const seen = screens.some((s) => x + 100 > s.x && x < s.x + s.width - 100 && y >= s.y - 20 && y < s.y + s.height - 100)
  if (seen) return bounds
  const anywhere = { ...bounds }
  delete anywhere.x
  delete anywhere.y
  return anywhere
}
