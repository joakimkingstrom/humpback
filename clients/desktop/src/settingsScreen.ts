/**
 * The settings window: what it shows (made here from the settings), and the changes it can ask
 * for. The window's own script is `settings-screen/settings.js`; the app keeps the settings.
 */
import { keyLabel, sameKeys } from './keys'
import type { Settings } from './settings'
import { ACTION_NAMES, ACTIONS, DEFAULT_SHORTCUTS, type Action } from './shortcuts'

export type ShortcutRow = {
  action: Action
  name: string
  /** As the system shows keys (⌘⌥P), or null: none. */
  keys: string | null
  isDefault: boolean
  /** Couldn't be registered: another app has these keys. */
  taken: boolean
}

export type SettingsView = {
  mac: boolean
  version: string
  server: string | null
  notifications: Settings['notifications']
  keepPlaying: boolean
  updates: boolean
  shortcuts: ShortcutRow[]
  /** The shortcut listening for its keys. */
  recording: Action | null
  /** A word about the last change (a problem with the keys pressed, keys moved). */
  note: string | null
  /** The update's line (Restart to update to 0.2.0), or null. */
  update: string | null
}

const TOGGLES = ['track', 'paused', 'keepPlaying', 'updates'] as const
export type Toggle = (typeof TOGGLES)[number]

export type SettingsChange =
  | { kind: 'toggle'; setting: Toggle; on: boolean }
  | { kind: 'record'; action: Action }
  | { kind: 'stop' }
  | { kind: 'clear'; action: Action }
  | { kind: 'defaults' }
  | { kind: 'check-updates' }
  | { kind: 'update' }
  | { kind: 'change-server' }

export function settingsView(
  settings: Settings,
  state: { mac: boolean; version: string; failed: string[]; recording: Action | null; note: string | null; update: string | null },
): SettingsView {
  const { mac } = state
  return {
    mac,
    version: state.version,
    server: settings.server,
    notifications: { ...settings.notifications },
    keepPlaying: settings.keepPlaying,
    updates: settings.updates,
    shortcuts: ACTIONS.map((action) => {
      const keys = settings.shortcuts[action]
      const defaults = DEFAULT_SHORTCUTS[action]
      return {
        action,
        name: ACTION_NAMES[action],
        keys: keys ? keyLabel(keys, mac) : null,
        isDefault: keys && defaults ? sameKeys(keys, defaults, mac) : keys === defaults,
        taken: Boolean(keys && state.failed.some((f) => sameKeys(f, keys, mac))),
      }
    }),
    recording: state.recording,
    note: state.note,
    update: state.update,
  }
}

const isAction = (a: unknown): a is Action => typeof a === 'string' && (ACTIONS as readonly string[]).includes(a)

/** What the window sent, if it's a change it can ask for (null: not one). */
export function settingsChange(sent: unknown): SettingsChange | null {
  if (!sent || typeof sent !== 'object') return null
  const c = sent as Record<string, unknown>
  switch (c.kind) {
    case 'toggle':
      return (TOGGLES as readonly unknown[]).includes(c.setting) && typeof c.on === 'boolean'
        ? { kind: 'toggle', setting: c.setting as Toggle, on: c.on }
        : null
    case 'record':
    case 'clear':
      return isAction(c.action) ? { kind: c.kind, action: c.action } : null
    case 'stop':
    case 'defaults':
    case 'check-updates':
    case 'update':
    case 'change-server':
      return { kind: c.kind }
    default:
      return null
  }
}
