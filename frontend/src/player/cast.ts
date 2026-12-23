import { useSyncExternalStore } from 'react'
import { api, unwrap } from '../api/client'
import type { QueueItem } from '../api/player'
import { getPlayerState, remoteEnded, remoteState, remoteTime, setRemote, type Remote } from './engine'

/**
 * Casting to a Chromecast (Chrome only: Google's Cast library). With the admin's Cast app it's
 * Humpback's own receiver (public/cast/receiver.html); without one, Google's default media
 * receiver. While casting, the engine sends each song to the TV (a signed link it can fetch
 * itself) and the TV tells it where it is; stopping brings it back here, paused, where it was.
 */

const NAMESPACE = 'urn:x-cast:com.plekstender.app'
const SDK = 'https://www.gstatic.com/cv/js/sender/v1/cast_sender.js?loadCascadeFramework=1'
const DEFAULT_RECEIVER = 'CC1AD845'

/** `games`: the receiver said it shows games (cast/games.js), so they go to the TV. */
export type CastState = { available: boolean; connected: boolean; device: string | null; own: boolean; games: boolean }
let state: CastState = { available: false, connected: false, device: null, own: false, games: false }
const listeners = new Set<() => void>()
function set(next: Partial<CastState>) {
  state = { ...state, ...next }
  for (const l of listeners) l()
}

export function useCast(): CastState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => state,
    () => state,
  )
}

// The parts of Google's library used here (it has no types of its own).
type Session = {
  loadMedia: (request: unknown) => Promise<unknown>
  getMediaSession: () => { idleReason?: string | null } | null
  sendMessage: (ns: string, message: unknown) => Promise<unknown>
  addMessageListener: (ns: string, listener: (ns: string, message: string) => void) => void
  getCastDevice: () => { friendlyName: string }
}
type Framework = {
  CastContext: { getInstance: () => Context }
  RemotePlayer: new () => Player
  RemotePlayerController: new (p: Player) => Controller
  RemotePlayerEventType: Record<string, string>
  CastContextEventType: Record<string, string>
  SessionState: Record<string, string>
}
type Context = {
  setOptions: (o: unknown) => void
  requestSession: () => Promise<unknown>
  getCurrentSession: () => Session | null
  endCurrentSession: (stop: boolean) => void
  addEventListener: (type: string, fn: (e: { sessionState: string }) => void) => void
}
type Player = {
  isConnected: boolean
  currentTime: number
  playerState: string | null
  isPaused: boolean
  volumeLevel: number
  isMuted: boolean
}
type Controller = {
  addEventListener: (type: string, fn: () => void) => void
  playOrPause: () => void
  seek: () => void
  setVolumeLevel: () => void
  muteOrUnmute: () => void
}
type Chrome = {
  cast: {
    media: {
      MediaInfo: new (url: string, type: string) => Record<string, unknown>
      MusicTrackMediaMetadata: new () => Record<string, unknown>
      LoadRequest: new (info: unknown) => Record<string, unknown>
      DEFAULT_MEDIA_RECEIVER_APP_ID: string
    }
    Image: new (url: string) => unknown
    AutoJoinPolicy: Record<string, string>
  }
}
const cast = () => (window as unknown as { cast?: { framework?: Framework } }).cast?.framework
const chrome = () => (window as unknown as { chrome?: Chrome }).chrome

let started: Promise<boolean> | null = null

/** Get casting ready (once): Chrome only; with the admin's app id, Humpback's receiver. */
export function initCast(appId: string | null): Promise<boolean> {
  if (started) return started
  started = new Promise((resolve) => {
    if (typeof window === 'undefined' || !('chrome' in window) || !/Chrome\//.test(navigator.userAgent)) return resolve(false)
    ;(window as unknown as { __onGCastApiAvailable: (ok: boolean) => void }).__onGCastApiAvailable = (ok) => {
      if (!ok || !cast()) return resolve(false)
      setUp(appId)
      resolve(true)
    }
    const script = document.createElement('script')
    script.src = SDK
    script.async = true
    script.onerror = () => resolve(false)
    document.head.appendChild(script)
  })
  return started
}

let player: Player | null = null
let controller: Controller | null = null
let wasPlaying = false

function setUp(appId: string | null) {
  const fw = cast()!
  const ctx = fw.CastContext.getInstance()
  ctx.setOptions({
    receiverApplicationId: appId ?? chrome()?.cast.media.DEFAULT_MEDIA_RECEIVER_APP_ID ?? DEFAULT_RECEIVER,
    autoJoinPolicy: chrome()?.cast.AutoJoinPolicy.ORIGIN_SCOPED,
  })
  set({ available: true, own: appId !== null })
  player = new fw.RemotePlayer()
  controller = new fw.RemotePlayerController(player)
  const E = fw.RemotePlayerEventType
  controller.addEventListener(E.IS_CONNECTED_CHANGED, () => {
    const p = player!
    if (p.isConnected) {
      const session = ctx.getCurrentSession()
      set({ connected: true, device: session?.getCastDevice().friendlyName ?? null, games: false })
      void setRemote(remote)
      // Ask what the receiver can do: one that shows games says so (older ones, and Google's,
      // say nothing, and games stay where they're played).
      session?.addMessageListener(NAMESPACE, (_, message) => heard(message))
      tellReceiver({ type: 'hello' })
    } else {
      set({ connected: false, device: null, games: false })
      void setRemote(null)
    }
  })
  controller.addEventListener(E.CURRENT_TIME_CHANGED, () => player && remoteTime(player.currentTime))
  controller.addEventListener(E.PLAYER_STATE_CHANGED, () => {
    const s = player?.playerState
    if (s === 'PLAYING') {
      wasPlaying = true
      remoteState('playing')
    } else if (s === 'PAUSED') remoteState('paused')
    else if (s === 'BUFFERING') remoteState('buffering')
    else if (s === 'IDLE' && wasPlaying) {
      wasPlaying = false
      if (ctx.getCurrentSession()?.getMediaSession()?.idleReason === 'FINISHED') remoteEnded()
    }
  })
}

type ReceiverMessage = { type?: string; games?: number; playing?: string }
const waiting = new Set<(msg: ReceiverMessage) => void>()

/** A message from the receiver (a JSON string). */
function heard(message: string) {
  try {
    const msg = JSON.parse(message) as ReceiverMessage
    if (msg.type === 'hello' && Number(msg.games) >= 1) set({ games: true })
    waiting.forEach((f) => f(msg))
  } catch {
    // not ours
  }
}

/** Wait for the receiver to say something (`match`), for at most `ms`: whether it did. */
export function hearFromReceiver(match: (msg: ReceiverMessage) => boolean, ms: number): Promise<boolean> {
  return new Promise((resolve) => {
    const done = (said: boolean) => {
      waiting.delete(listener)
      window.clearTimeout(timer)
      resolve(said)
    }
    const listener = (msg: ReceiverMessage) => match(msg) && done(true)
    const timer = window.setTimeout(() => done(false), ms)
    waiting.add(listener)
  })
}

/** Whether games go to the Chromecast: one is on, and it shows them. */
export function castsGames(): boolean {
  return state.connected && state.games
}

/** Pick a device (Chrome's own picker) and cast to it. */
export async function startCasting(): Promise<void> {
  await cast()?.CastContext.getInstance().requestSession()
}

export function stopCasting() {
  cast()?.CastContext.getInstance().endCurrentSession(true)
}

/** Something for Humpback's receiver (karaoke's lyrics, say); nothing on Google's. */
export function tellReceiver(message: unknown) {
  if (!state.connected || !state.own) return
  void cast()
    ?.CastContext.getInstance()
    .getCurrentSession()
    ?.sendMessage(NAMESPACE, message)
    .catch(() => undefined)
}

type Media = { url: string; cover: string | null; content_type: string }

function media(server: number, itemKey: number): Promise<Media> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/cast/media', { params: { path: { library_id: server } }, body: { item_key: itemKey } }),
  )
}

/** The engine's remote, through the TV. */
const remote: Remote = {
  async load(item: QueueItem, at: number, autoplay: boolean) {
    const session = cast()?.CastContext.getInstance().getCurrentSession()
    const c = chrome()?.cast
    const libraryId = getPlayerState().libraryId
    if (!session || !c || libraryId === null) throw new Error('Not casting')
    const m = await media(libraryId, item.item_key)
    const info = new c.media.MediaInfo(m.url, m.content_type)
    const meta = new c.media.MusicTrackMediaMetadata()
    meta.title = item.title
    meta.artist = item.artist ?? ''
    meta.albumName = item.album ?? ''
    if (m.cover) meta.images = [new c.Image(m.cover)]
    info.metadata = meta
    info.streamType = 'BUFFERED'
    info.customData = { itemKey: item.item_key }
    const request = new c.media.LoadRequest(info)
    request.currentTime = at
    request.autoplay = autoplay
    wasPlaying = false
    await session.loadMedia(request)
  },
  play() {
    if (player?.isPaused) controller?.playOrPause()
  },
  pause() {
    if (player && !player.isPaused) controller?.playOrPause()
  },
  seek(seconds: number) {
    if (!player) return
    player.currentTime = seconds
    controller?.seek()
  },
  volume(volume: number, muted: boolean) {
    if (!player) return
    player.volumeLevel = volume
    controller?.setVolumeLevel()
    if (player.isMuted !== muted) controller?.muteOrUnmute()
  },
}
