import { useSyncExternalStore } from 'react'
import { api, unwrap } from '../api/client'
import type { QueueItem } from '../api/player'
import { getPlayerState, remoteEnded, remoteState, remoteTime, setRemote, type Remote } from './engine'

/**
 * Casting to a Chromecast (Chrome only: Google's Cast library). With the admin's Cast app it's
 * Plekstender's own receiver (public/cast/receiver.html); without one, Google's default media
 * receiver. While casting, the engine sends each song to the TV (a signed link it can fetch
 * itself) and the TV tells it where it is; stopping brings it back here, paused, where it was.
 */

const NAMESPACE = 'urn:x-cast:com.plekstender.app'
const SDK = 'https://www.gstatic.com/cv/js/sender/v1/cast_sender.js?loadCascadeFramework=1'
const DEFAULT_RECEIVER = 'CC1AD845'

export type CastState = { available: boolean; connected: boolean; device: string | null; own: boolean }
let state: CastState = { available: false, connected: false, device: null, own: false }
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

/** Get casting ready (once): Chrome only; with the admin's app id, Plekstender's receiver. */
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
      set({ connected: true, device: ctx.getCurrentSession()?.getCastDevice().friendlyName ?? null })
      void setRemote(remote)
    } else {
      set({ connected: false, device: null })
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

/** Pick a device (Chrome's own picker) and cast to it. */
export async function startCasting(): Promise<void> {
  await cast()?.CastContext.getInstance().requestSession()
}

export function stopCasting() {
  cast()?.CastContext.getInstance().endCurrentSession(true)
}

/** Something for Plekstender's receiver (karaoke's lyrics, say); nothing on Google's. */
export function tellReceiver(message: unknown) {
  if (!state.connected || !state.own) return
  void cast()
    ?.CastContext.getInstance()
    .getCurrentSession()
    ?.sendMessage(NAMESPACE, message)
    .catch(() => undefined)
}

type Media = { url: string; cover: string | null; content_type: string }

function media(server: number, ratingKey: number): Promise<Media> {
  return unwrap(
    api.POST('/api/servers/{server_id}/cast/media', { params: { path: { server_id: server } }, body: { rating_key: ratingKey } }),
  )
}

/** The engine's remote, through the TV. */
const remote: Remote = {
  async load(item: QueueItem, at: number, autoplay: boolean) {
    const session = cast()?.CastContext.getInstance().getCurrentSession()
    const c = chrome()?.cast
    const serverId = getPlayerState().serverId
    if (!session || !c || serverId === null) throw new Error('Not casting')
    const m = await media(serverId, item.rating_key)
    const info = new c.media.MediaInfo(m.url, m.content_type)
    const meta = new c.media.MusicTrackMediaMetadata()
    meta.title = item.title
    meta.artist = item.artist ?? ''
    meta.albumName = item.album ?? ''
    if (m.cover) meta.images = [new c.Image(m.cover)]
    info.metadata = meta
    info.streamType = 'BUFFERED'
    info.customData = { ratingKey: item.rating_key }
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
