/**
 * The bridge between the desktop app and Play, as your server serves it: what Play can tell the
 * app (`window.plekstender.native`), and what the app asks Play to do. Play looks for it and,
 * in a plain browser, where there's none, does what it always has.
 *
 * Versioned: a change that an older Play wouldn't understand gets a new version, and Play
 * checks `version` before using what's new. (Only types here: the preload can't load more.)
 */

export const BRIDGE_VERSION = 1

/** What the app asks Play to do: from a shortcut, the tray or the menu. */
export type Command =
  | { kind: 'play-pause' }
  | { kind: 'next' }
  | { kind: 'previous' }
  | { kind: 'moar' }
  /** Rate the track playing: 1 to 5 stars (Plex's 2 to 10). */
  | { kind: 'rate'; stars: 1 | 2 | 3 | 4 | 5 }

/** What's playing, as Play tells the app (null: nothing). */
export type NowPlaying = {
  /** The same for as long as the same track plays (its queue item). */
  key: string
  title: string
  artist: string | null
  album: string | null
  /** The cover's address on the server (absolute), for the notification. */
  cover: string | null
  playing: boolean
  /** Plex's 0 to 10 (half stars), or null. */
  rating: number | null
}

export type NativeBridge = {
  version: number
  platform: 'darwin' | 'win32' | 'linux'
  /** The app's own version (0.1.0). */
  app: string
  /** What's playing changed: the tray, the window's title and the notifications follow it. */
  nowPlaying(now: NowPlaying | null): void
  /** Commands from the app; returns a function that stops listening. */
  onCommand(listener: (command: Command) => void): () => void
}

/** The channels between the preload and the app's main process. */
export const CHANNEL = {
  nowPlaying: 'plekstender:now-playing',
  command: 'plekstender:command',
  connect: 'plekstender:connect',
  connectInfo: 'plekstender:connect-info',
  settingsView: 'plekstender:settings-view',
  settingsChange: 'plekstender:settings-change',
  settingsChanged: 'plekstender:settings-changed',
} as const
