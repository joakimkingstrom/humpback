import { useEffect, useState, useSyncExternalStore } from 'react'
import type { QueueItem } from '../api/player'
import { current, getPlayerState, playingTime } from './engine'
import type { KaraokeMode, Line } from './karaoke'
import type { TvGame } from './tvGame'

/**
 * The TV window: a second window showing what's playing (or karaoke and sing-along), big and
 * without controls, to put on a TV (an Apple TV as a display over AirPlay, or any second
 * screen), while this window stays the remote. It plays nothing itself: this window tells it,
 * on a BroadcastChannel, what's playing and where (a few times a second; it runs the clock in
 * between), karaoke's lines when it's open, and a game while one's on (player/tvGame.ts).
 */

const NAME = 'humpback-tv'
const EVERY = 250 // ms between updates
const GONE = 5000 // ms without a word from the TV window: it's closed

export type TvItem = Pick<QueueItem, 'item_id' | 'item_key' | 'title' | 'artist' | 'album' | 'thumb' | 'artist_item_key' | 'album_item_key'>
export type TvKaraoke = { mode: KaraokeMode; lines: Line[]; byWord: boolean; nudge: number; size: number }
export type TvState = {
  libraryId: number | null
  item: TvItem | null
  position: number
  duration: number
  playing: boolean
  sentAt: number // (Date.now() when sent: the TV window runs the clock on from it)
  karaoke: TvKaraoke | null
  /** A game, shown instead of what's playing (absent from an older window). */
  game?: TvGame | null
}
type Message = { type: 'state'; state: TvState } | { type: 'hello' } | { type: 'bye' } | { type: 'karaoke'; mode: KaraokeMode | null }

let channel: BroadcastChannel | null = null
function chan(): BroadcastChannel | null {
  if (!channel && typeof BroadcastChannel !== 'undefined') channel = new BroadcastChannel(NAME)
  return channel
}

// --- this window (the player) -------------------------------------------------------------

let karaoke: TvKaraoke | null = null
let seen = 0 // when the TV window last said it's there
const listeners = new Set<() => void>()
const isOpen = () => Date.now() - seen < GONE

let game: TvGame | null = null
let gameSent = 'null'

/** A game for the TV window (null: none). Sent at once when it changes, so a pick shows there
 * straight away. */
export function setTvGame(next: TvGame | null) {
  const text = JSON.stringify(next)
  if (text === gameSent) return
  game = next
  gameSent = text
  send()
}

/** Karaoke's lines for the TV window (null: what's playing). */
export function setTvKaraoke(next: TvKaraoke | null) {
  karaoke = next
  send()
}

/**
 * What the TV window shows: what's playing, karaoke or sing-along. The TV's own (its switch
 * changes only the TV, not this window), and karaoke opened here shows there too. Its
 * lines are fetched here (TvKaraokeFeed), with karaoke's timing nudge and size when it's open
 * here.
 */
export type TvTweaks = { nudge: number; size: number }
let mode: KaraokeMode | null = null
let tweaks: TvTweaks = { nudge: 0, size: 1 }
const modeListeners = new Set<() => void>()
const told = () => modeListeners.forEach((l) => l())
export function setTvMode(next: KaraokeMode | null) {
  mode = next
  told()
}
export function setTvTweaks(next: TvTweaks) {
  tweaks = next
  told()
}
export function useTvMode(): { mode: KaraokeMode | null; tweaks: TvTweaks } {
  const m = useSyncExternalStore(
    (l) => {
      modeListeners.add(l)
      return () => modeListeners.delete(l)
    },
    () => mode,
  )
  const t = useSyncExternalStore(
    (l) => {
      modeListeners.add(l)
      return () => modeListeners.delete(l)
    },
    () => tweaks,
  )
  return { mode: m, tweaks: t }
}

function send() {
  if (!isOpen()) return
  const s = getPlayerState()
  const item = current()
  const state: TvState = {
    libraryId: s.libraryId,
    item: item
      ? {
          item_id: item.item_id,
          item_key: item.item_key,
          title: item.title,
          artist: item.artist,
          album: item.album,
          thumb: item.thumb,
          artist_item_key: item.artist_item_key,
          album_item_key: item.album_item_key,
        }
      : null,
    position: playingTime(),
    duration: s.duration,
    playing: s.status === 'playing',
    sentAt: Date.now(),
    karaoke,
    game,
  }
  chan()?.postMessage({ type: 'state', state } satisfies Message)
}

/** Its button's icon: a screen with a small arrow out of it. */
export const TV_WINDOW_ICON = 'M3 4.5h18v12H3zM8 20.5h8M12 16.5v4M10 12.5l4-4M11 8.5h3v3'

/** A Mac (not an iPad, which says it's one too): AirPlay to a TV is a separate display there. */
export function isMac(ua = navigator.userAgent, touchPoints = navigator.maxTouchPoints ?? 0): boolean {
  return /Macintosh/.test(ua) && touchPoints <= 1
}

let opening = 0 // when the TV window was last opened from here

/** Open the TV window (or bring it forward). (Opening it takes this window out of full screen:
 * karaoke stays open, the TV window showing it.) */
export function openTvWindow() {
  opening = Date.now()
  window.open('/tv', 'humpback-tv', 'popup,width=1280,height=720')
}

/** Whether this window has just opened the TV window, or it's open (so leaving full screen
 * isn't leaving karaoke). */
export function tvWindowGoing(): boolean {
  return isOpen() || Date.now() - opening < 3000
}

/** Answer the TV window while it's open (in Layout, once). */
export function serveTvWindow(): () => void {
  const ch = chan()
  if (!ch) return () => undefined
  let wasOpen = false
  const changed = () => {
    if (isOpen() !== wasOpen) {
      wasOpen = isOpen()
      listeners.forEach((l) => l())
    }
  }
  const heard = (e: MessageEvent<Message>) => {
    if (e.data.type === 'hello') seen = Date.now()
    if (e.data.type === 'bye') seen = 0
    // The TV window's own switch: what's playing, karaoke or sing-along, on the TV only.
    if (e.data.type === 'karaoke') setTvMode(e.data.mode)
    changed()
    send()
  }
  ch.addEventListener('message', heard)
  const timer = window.setInterval(() => {
    changed()
    send()
  }, EVERY)
  return () => {
    ch.removeEventListener('message', heard)
    window.clearInterval(timer)
  }
}

/** Whether the TV window is open. */
export function useTvWindowOpen(): boolean {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    isOpen,
    () => false,
  )
}

// --- the TV window --------------------------------------------------------------------------

/** From the TV window: show what's playing, karaoke or sing-along (null: what's playing). */
export function askKaraoke(mode: KaraokeMode | null) {
  chan()?.postMessage({ type: 'karaoke', mode } satisfies Message)
}

/** What the player says is playing (null until it says). The TV window says hello now and
 * then, so the player knows it's there, and goodbye when it closes. */
export function useTvState(): TvState | null {
  const [state, setState] = useState<TvState | null>(null)
  useEffect(() => {
    const ch = chan()
    if (!ch) return
    const heard = (e: MessageEvent<Message>) => e.data.type === 'state' && setState(e.data.state)
    ch.addEventListener('message', heard)
    const hello = () => ch.postMessage({ type: 'hello' } satisfies Message)
    hello()
    const timer = window.setInterval(hello, 2000)
    const bye = () => ch.postMessage({ type: 'bye' } satisfies Message)
    window.addEventListener('pagehide', bye)
    return () => {
      ch.removeEventListener('message', heard)
      window.clearInterval(timer)
      window.removeEventListener('pagehide', bye)
      bye()
    }
  }, [])
  return state
}

/** Where the track is, every frame: from the last word, run on while it's playing. */
export function tvTime(state: TvState | null, now = Date.now()): number {
  if (!state) return 0
  const t = state.position + (state.playing ? (now - state.sentAt) / 1000 : 0)
  return state.duration ? Math.min(t, state.duration) : t
}
