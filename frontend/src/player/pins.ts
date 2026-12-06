import { useMe, useSetPreferences } from '../api/hooks'
import type { Schemas } from '../api/client'
import type { MenuTarget } from './quickMenu'

/** What's pinned to Play's sidebar (per account): albums, artists, playlists and radios, each
 * with what the sidebar shows for it. */

export type Pin = Schemas['Pin']

export const MOST_PINS = 60

const samePin = (a: Pick<Pin, 'kind' | 'key'>, b: Pick<Pin, 'kind' | 'key'>) => a.kind === b.kind && a.key === b.key

/** The pin for a menu's target (songs aren't pinned). */
export function pinFor(t: MenuTarget): Pin | null {
  switch (t.kind) {
    case 'album':
      return { kind: 'album', key: String(t.key), title: t.title, subtitle: t.artist ?? null, thumb: t.thumb ?? null }
    case 'artist':
      return { kind: 'artist', key: String(t.key), title: t.title, subtitle: 'Artist', thumb: t.thumb ?? null }
    case 'playlist':
      return {
        kind: 'playlist',
        key: t.id !== null ? String(t.id) : `plex:${t.plexKey}`,
        title: t.title,
        subtitle: 'Playlist',
        thumb: t.thumb ?? null,
      }
    case 'station':
      return { kind: 'station', key: t.station, title: t.title, subtitle: 'Radio', thumb: null }
    case 'radio':
      return { kind: 'station', key: `radio:${t.station.id}`, title: t.title, subtitle: 'Your station', thumb: String(t.station.picture) }
    default:
      return null
  }
}

/** Pinned or not: the new list (newly pinned at the end; past the most, the oldest go). */
export function togglePinIn(pins: Pin[], pin: Pin): Pin[] {
  if (pins.some((p) => samePin(p, pin))) return pins.filter((p) => !samePin(p, pin))
  return [...pins, pin].slice(-MOST_PINS)
}

export function usePins() {
  const pins = useMe().data?.preferences?.play_pins ?? []
  const save = useSetPreferences()
  return {
    pins,
    isPinned: (pin: Pin) => pins.some((p) => samePin(p, pin)),
    toggle: (pin: Pin) => save.mutate({ play_pins: togglePinIn(pins, pin) }),
    set: (next: Pin[]) => save.mutate({ play_pins: next }),
  }
}
