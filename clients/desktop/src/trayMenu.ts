import type { Command, NowPlaying } from './bridge'
import { choices, isCurrent, scaleOf } from './ratings'

/** One line of the tray's menu (the app makes Electron's menu from these). */
export type Line =
  | { kind: 'label'; label: string }
  | { kind: 'command'; label: string; command: Command; enabled: boolean }
  /** Rating the track: as the person rates (halves, whole stars, or Dislike and Like). */
  | { kind: 'stars'; label: string; choices: Choice[]; enabled: boolean }
  /** An update: ready to restart into, or to download. */
  | { kind: 'update'; label: string }
  | { kind: 'show' }
  | { kind: 'settings' }
  | { kind: 'change-server' }
  | { kind: 'quit' }
  | { kind: 'separator' }

/** A rating to choose (1 to 10), and whether the track has it. */
export type Choice = { rating: number; label: string; checked: boolean }

/** The ratings to choose from, as the person playing rates. */
export function ratingChoices(now: NowPlaying | null): Choice[] {
  const scale = scaleOf(now)
  return choices(scale).map((c) => ({ ...c, checked: isCurrent(c.rating, now?.rating ?? null, scale) }))
}

/** The tray's menu: what's playing at the top, the controls, its stars, then the app. */
export function trayMenu(now: NowPlaying | null, connected: boolean, update: string | null = null): Line[] {
  const has = connected && now !== null
  return [
    { kind: 'label', label: now ? [now.title, now.artist].filter(Boolean).join(' · ') : 'Nothing playing' },
    { kind: 'separator' },
    { kind: 'command', label: now?.playing ? 'Pause' : 'Play', command: { kind: 'play-pause' }, enabled: has },
    { kind: 'command', label: 'Next', command: { kind: 'next' }, enabled: has },
    { kind: 'command', label: 'Previous', command: { kind: 'previous' }, enabled: has },
    { kind: 'command', label: 'MOAR!', command: { kind: 'moar' }, enabled: has },
    { kind: 'stars', label: 'Rate', choices: ratingChoices(now), enabled: has },
    { kind: 'separator' },
    ...(update ? ([{ kind: 'update', label: update }, { kind: 'separator' }] as const) : []),
    { kind: 'show' },
    { kind: 'settings' },
    { kind: 'change-server' },
    { kind: 'quit' },
  ]
}
