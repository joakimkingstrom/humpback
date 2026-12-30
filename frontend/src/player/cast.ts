import { useSyncExternalStore } from 'react'
import { api, unwrap } from '../api/client'
import type { QueueItem } from '../api/player'
import { nativeBridge, type AppCast, type CastTarget } from './native'
import { getPlayerState, remoteEnded, remoteState, remoteTime, setRemote, type Remote } from './engine'

/**
 * Casting to a Chromecast: in Chrome with Google's Cast library, and in the desktop app with its
 * own (the library only works in Chrome), which finds the devices for a list of ours. With the admin's Cast app it's
 * Humpback's own receiver (public/cast/receiver.html); without one, Google's default media
 * receiver. While casting, the engine sends each song to the TV (a signed link it can fetch
 * itself) and the TV tells it where it is; stopping brings it back here, paused, where it was.
 */

const NAMESPACE = 'urn:x-cast:com.plekstender.app'
const SDK = 'https://www.gstatic.com/cv/js/sender/v1/cast_sender.js?loadCascadeFramework=1'
const DEFAULT_RECEIVER = 'CC1AD845'

/** `games`: the receiver said it shows games (cast/games.js), so they go to the TV. `lists`: the
 * devices are picked from our own list (the desktop app), not Chrome's. */
export type CastState = {
  available: boolean
  connected: boolean
  device: string | null
  own: boolean
  games: boolean
  lists: boolean
}
let state: CastState = { available: false, connected: false, device: null, own: false, games: false, lists: false }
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

/** Get casting ready (once), in Chrome or the desktop app; with the admin's app id, Humpback's
 * receiver. */
export function initCast(appId: string | null): Promise<boolean> {
  if (started) return started
  const app = nativeBridge()
  if (app) {
    if (app.cast) setUpApp(app.cast, appId)
    return (started = Promise.resolve(Boolean(app.cast)))
  }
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
/** Stopped here (not on the TV, nor by losing it): what was playing carries on here. */
let stopping = false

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
      stopping = false
      const session = ctx.getCurrentSession()
      set({ connected: true, device: session?.getCastDevice().friendlyName ?? null, games: false })
      void setRemote(remote)
      // Ask what the receiver can do: one that shows games says so (older ones, and Google's,
      // say nothing, and games stay where they're played).
      session?.addMessageListener(NAMESPACE, (_, message) => heard(message))
      tellReceiver({ type: 'hello' })
    } else {
      set({ connected: false, device: null, games: false })
      void setRemote(null, stopping)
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

/** The desktop app's casting, and the receiver it starts. */
let inApp: { cast: AppCast; receiver: string; target: string | null } | null = null

function setUpApp(cast: AppCast, appId: string | null) {
  const ours = (inApp = { cast, receiver: appId ?? DEFAULT_RECEIVER, target: null as string | null })
  set({ available: true, own: appId !== null, lists: true })
  cast.onEvent((e) => {
    if (e.kind === 'casting') {
      // (Another AirPlay speaker: the music's gone there already.)
      if (ours.target === e.target.id) return set({ device: e.target.name })
      ours.target = e.target.id
      set({ connected: true, device: e.target.name, own: appId !== null && e.target.id !== AIRPLAY, games: false })
      void setRemote(appRemote(cast))
      tellReceiver({ type: 'hello' })
    } else if (e.kind === 'over') {
      ours.target = null
      set({ connected: false, device: null, games: false })
      // (Stopped by the person: it carries on here if it was playing. Lost: it waits, paused.)
      void setRemote(null, e.why === 'stopped')
    } else if (e.kind === 'playing') {
      remoteTime(e.time)
      remoteState(e.state)
    } else if (e.kind === 'finished') remoteEnded()
    else if (e.kind === 'failed') remoteState('paused')
    else heard(e.text)
  })
}

/** What AirPlay goes by among the desktop app's devices. */
export const AIRPLAY = 'airplay'

/** Whether the desktop app has AirPlay (on a Mac). */
export const hasAirPlay = () => Boolean(inApp?.cast.pickAirPlay)

/** Apple's AirPlay picker, at this button. Whether it could be shown. */
export async function pickAppAirPlay(at: DOMRect): Promise<boolean> {
  const { x, y, width, height } = at
  return (await inApp?.cast.pickAirPlay?.({ x, y, width, height }).catch(() => false)) ?? false
}

/** Look for Chromecasts (the desktop app): the list as it changes, until it's stopped. */
export function lookForDevices(listener: (devices: CastTarget[]) => void): () => void {
  return inApp?.cast.look(listener) ?? (() => undefined)
}

/** The one it's casting to, in the desktop app's list. */
export const castTarget = () => inApp?.target ?? null

/** Cast to one from the list. Whether it worked (`unproven`: it couldn't prove it's a real
 * Chromecast, so it was sent nothing). */
export async function castTo(id: string): Promise<boolean | 'unproven'> {
  return (await inApp?.cast.start(id, inApp.receiver).catch(() => false)) ?? false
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
  if (inApp) return inApp.cast.stop()
  stopping = true
  cast()?.CastContext.getInstance().endCurrentSession(true)
}

/** Something for Humpback's receiver (karaoke's lyrics, say); nothing on Google's. */
export function tellReceiver(message: unknown) {
  if (!state.connected || !state.own) return
  if (inApp) return inApp.cast.say(JSON.stringify(message))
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

/** What Apple's player plays as it is. */
const APPLE_PLAYS = /^audio\/(mpeg|mp4|x-m4a|aac|flac|x-flac|wav|x-wav|aiff|x-aiff)$/

/** The track made into an MP4 by the server, as for Safari's AirPlay: for what Apple's player
 * can't play (Ogg, Opus, DSD…). */
async function asMp4(library: number, itemKey: number) {
  const { base } = await unwrap(api.POST('/api/libraries/{library_id}/airplay', { params: { path: { library_id: library } } }))
  return { url: `${base}/${itemKey}.mp4?l=true`, contentType: 'video/mp4' }
}

/** The engine's remote, through the desktop app. */
function appRemote(app: AppCast): Remote {
  return {
    async load(item, at, autoplay) {
      const libraryId = getPlayerState().libraryId
      if (libraryId === null) throw new Error('Not casting')
      const m = await media(libraryId, item.item_key)
      const air = inApp?.target === AIRPLAY
      const track = {
        url: m.url,
        contentType: m.content_type,
        cover: m.cover,
        title: item.title,
        artist: item.artist ?? '',
        album: item.album ?? '',
        itemKey: item.item_key,
      }
      if ((!air || APPLE_PLAYS.test(m.content_type)) && (await app.load(track, at, autoplay))) return
      if (!air || !(await app.load({ ...track, ...(await asMp4(libraryId, item.item_key)) }, at, autoplay)))
        throw new Error(
          inApp?.target === AIRPLAY ? 'This track couldn’t be played over AirPlay.' : 'The Chromecast couldn’t play this track.',
        )
    },
    play: () => app.play(),
    pause: () => app.pause(),
    seek: (seconds) => app.seek(seconds),
    volume: (volume, muted) => app.volume(volume, muted),
  }
}

/** The engine's remote, through Chrome. */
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
