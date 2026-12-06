import type { QueryClient } from '@tanstack/react-query'
import { api, errorMessage, unwrap } from '../api/client'
import { imageUrl, libraryKeys } from '../api/library'
import { current, getPlayerState, moar, next, previous, setItemRating, showNote, subscribePlayer, toggle } from './engine'

/**
 * The desktop app (clients/desktop): when Play runs in it, the app gives it a bridge,
 * `window.plekstender.native`. Play tells it what's playing (for the tray and the
 * notifications) and does what it asks (its shortcuts work when the app isn't in front, and
 * its tray and menu have the controls). In a browser there's no bridge, and none of this runs.
 *
 * The bridge's types are clients/desktop/src/bridge.ts; its version says what it can do.
 */

type Command =
  { kind: 'play-pause' } | { kind: 'next' } | { kind: 'previous' } | { kind: 'moar' } | { kind: 'rate'; stars: 1 | 2 | 3 | 4 | 5 }

export type NowPlayingForApp = {
  key: string
  title: string
  artist: string | null
  album: string | null
  cover: string | null
  playing: boolean
  rating: number | null
}

type NativeBridge = {
  version: number
  platform: string
  app: string
  nowPlaying(now: NowPlayingForApp | null): void
  onCommand(listener: (command: Command) => void): () => void
}

/** The desktop app's bridge, when Play's in the app (and the app's new enough). */
export function nativeBridge(): NativeBridge | null {
  const native = (window as { plekstender?: { native?: NativeBridge } }).plekstender?.native
  return native && typeof native.version === 'number' && native.version >= 1 ? native : null
}

/** What's playing, as the app wants it (null: nothing). */
export function nowPlayingForApp(): NowPlayingForApp | null {
  const s = getPlayerState()
  const item = current()
  if (!item || s.serverId === null) return null
  const cover = imageUrl(s.serverId, item.thumb, 256)
  return {
    key: String(item.item_id),
    title: item.title,
    artist: item.artist ?? null,
    album: item.album ?? null,
    cover: cover ? new URL(cover, location.origin).href : null,
    playing: s.status === 'playing',
    rating: item.user_rating ?? null,
  }
}

/** Connect Play to the desktop app, if it's in it: returns how to disconnect. */
export function connectNative(qc: QueryClient): () => void {
  const native = nativeBridge()
  if (!native) return () => undefined
  let said = ''
  const tell = () => {
    const now = nowPlayingForApp()
    // (The player's state changes many times a second as it plays: the app hears of changes.)
    const words = JSON.stringify(now)
    if (words === said) return
    said = words
    native.nowPlaying(now)
  }
  tell()
  const stopPlayer = subscribePlayer(tell)
  const stopCommands = native.onCommand((command) => void run(command, qc))
  return () => {
    stopPlayer()
    stopCommands()
  }
}

/** Do what the app asks. */
export async function run(command: Command, qc: QueryClient): Promise<void> {
  switch (command.kind) {
    case 'play-pause':
      return toggle()
    case 'next':
      return next()
    case 'previous':
      return previous()
    case 'moar':
      return moar()
    case 'rate':
      return rateCurrent(command.stars, qc)
  }
}

const STARS = ['★', '★★', '★★★', '★★★★', '★★★★★']

/** Rate the track playing (from a shortcut, say), and say so in the bar. */
async function rateCurrent(stars: 1 | 2 | 3 | 4 | 5, qc: QueryClient) {
  const s = getPlayerState()
  const item = current()
  if (!item || s.serverId === null || !Number.isInteger(stars) || stars < 1 || stars > 5) return
  const rating = stars * 2
  try {
    await unwrap(
      api.POST('/api/servers/{server_id}/ratings', {
        params: { path: { server_id: s.serverId } },
        body: { rating_key: item.rating_key, rating },
      }),
    )
    setItemRating(item.rating_key, rating)
    void qc.invalidateQueries({ queryKey: libraryKeys.library(s.serverId) })
    showNote(`${item.title}: ${STARS[stars - 1]}`)
  } catch (error) {
    showNote(`Couldn’t rate ${item.title}: ${errorMessage(error)}`)
  }
}
