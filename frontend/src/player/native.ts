import type { QueryClient } from '@tanstack/react-query'
import { api, errorMessage, unwrap } from '../api/client'
import { keys } from '../api/hooks'
import { imageUrl, libraryKeys } from '../api/library'
import { connectAppNavigation, type AppHistory } from '../appNavigation'
import { liked, STARS as HALF_STARS, type RatingScale } from '../components/ratingScale'
import { openNowPlaying } from './nowPlaying'
import { guestDjOf, OUR_DJS } from './stations'
import { reloadPlay } from '../reload'
import {
  canGoBack,
  canSkip,
  current,
  getPlayerState,
  handOver,
  jumpTo,
  moar,
  next,
  preferredGuestDj,
  previous,
  setGuestDj,
  setItemRating,
  showNote,
  subscribePlayer,
  toggle,
  tuneStation,
  type PlayerState,
} from './engine'

/**
 * The desktop app (clients/desktop): when Play runs in it, the app gives it a bridge,
 * `window.humpback.native`. Play tells it what's playing (for the tray and the
 * notifications) and does what it asks (its shortcuts work when the app isn't in front, and
 * its tray and menu have the controls). In a browser there's no bridge, and none of this runs.
 *
 * The bridge's types are clients/desktop/src/bridge.ts; its version says what it can do.
 */

type Command =
  | { kind: 'play-pause' }
  | { kind: 'next' }
  | { kind: 'previous' }
  | { kind: 'moar' }
  /** (5) `id`: a shortcut's rating, which its notification may ask to undo. (6) `rating`, 1 to
   * 10, as the person rates (a half star, a like); `stars` for an app before it. */
  | { kind: 'rate'; stars: 1 | 2 | 3 | 4 | 5; rating?: number; id?: number }
  /** (2) The app's Reload: done here, keeping the music going. */
  | { kind: 'reload'; fully: boolean }
  /** (5) Undo the rating the app's shortcut asked for (its notification's Undo). */
  | { kind: 'undo-rating'; id: number }
  /** (7) The DJ on what's playing (a station's own, or the guest DJ): off (null), or this one. */
  | { kind: 'dj'; dj: string | null }
  /** (7) Play this queue item (from Up next); nothing if it's left the queue. */
  | { kind: 'play-item'; id: number }
  /** (7) Open Now playing (the widget's cover). */
  | { kind: 'now-playing' }
  /** (8) A public link opened in the app: its page's address, and its token. */
  | { kind: 'shared'; link: string; token: string }

export type NowPlayingForApp = {
  key: string
  title: string
  artist: string | null
  album: string | null
  cover: string | null
  playing: boolean
  rating: number | null
  /** (6) How the person rates (ratingScale.ts): the app's tray and shortcuts follow it. */
  scale: RatingScale['scale']
  like: RatingScale['like']
  /** (7) Where in the track: `position` seconds at `at` (ms since 1970), of `duration`. Told
   * again when it jumps (a pause, a seek), not as it runs: the app counts on from `at`. */
  time: { position: number; duration: number; at: number }
  /** (7) The DJ: the one on now (a station's own, or the guest DJ; null: none), and the one
   * turning it on brings back (the last one on, else the guest DJ setting). */
  dj: { on: string | null; last: string | null; station: boolean }
  /** (7) Whether the buttons work: a station's rules can stop skipping and going back. */
  can: { previous: boolean; next: boolean }
  /** (7) The next few tracks, with their queue items (for `play-item`) and small covers. */
  upNext: { id: number; title: string; artist: string | null; cover: string | null }[]
}

/** How many of the next tracks the app hears of, and their covers' size (the widget's 28
 * points, at 2×). */
const UP_NEXT = 3
const UP_NEXT_COVER = 64

type Handled = 'reload' | 'titlebar' | 'undo-rating' | 'shared'

type NativeBridge = {
  version: number
  platform: string
  app: string
  nowPlaying(now: NowPlayingForApp | null): void
  onCommand(listener: (command: Command) => void): () => void
  /** (2) Whether the window can go back and forward, now and as it changes. */
  onHistory?(listener: (history: AppHistory) => void): () => void
  /** (2) Tell the app what Play does itself when asked; (3) and that it draws the title bar;
   * (5) and that it can undo a shortcut's rating; (8) and that it opens public links. */
  handles?(what: Handled[]): void
  /** (2) Whether a two-finger swipe goes back and forward (macOS's setting). */
  twoFingerSwipe?: boolean
  /** (3) The room the window's buttons take at the top's left and right, once Play draws the
   * title bar (null: the window has its usual one). */
  titleBar?: { left: number; right: number } | null
  /** (3) Play's colours, for the window buttons' strip on Windows and Linux. */
  colours?(colours: { background: string; text: string }): void
  /** (8) Show a public link that isn't in the library here: its own page, in a window of the
   * app's. */
  openLink?(link: string): void
  /** (9) Open the mini window for the page with this id, and close it. */
  openMini?(id: string): void
  closeMini?(): void
  /** (9) In the mini window: the window itself. */
  mini?: AppMiniWindow | null
  /** (10) Casting to a Chromecast, by the app itself. */
  cast?: AppCast
}

/** (10) A Chromecast the desktop app found. */
export type CastTarget = { id: string; name: string; model: string | null; screen: boolean }

/** (10) What happens while the desktop app casts (clients/desktop/src/bridge.ts). */
export type AppCastEvent =
  | { kind: 'casting'; target: CastTarget }
  | { kind: 'playing'; state: 'playing' | 'paused' | 'buffering'; time: number }
  | { kind: 'finished' }
  | { kind: 'failed' }
  | { kind: 'message'; text: string }
  | { kind: 'over'; why: 'stopped' | 'ended' | 'lost' }

export type AppCast = {
  look(listener: (targets: CastTarget[]) => void): () => void
  start(id: string, receiver: string): Promise<boolean | 'unproven'>
  stop(): void
  /** On a Mac: Apple's AirPlay picker, at this place in the page. */
  pickAirPlay?(at: { x: number; y: number; width: number; height: number }): Promise<boolean>
  load(
    track: { url: string; contentType: string; cover: string | null; title: string; artist: string; album: string; itemKey: number },
    at: number,
    autoplay: boolean,
  ): Promise<boolean>
  play(): void
  pause(): void
  seek(seconds: number): void
  volume(level: number, muted: boolean): void
  say(message: string): void
  onEvent(listener: (event: AppCastEvent) => void): () => void
}

/** (9) The mini window in the desktop app: with the system's frame or without one, and over the
 * other windows or not. */
export type MiniLook = { frame: boolean; onTop: boolean }
export type AppMiniWindow = {
  onLook(listener: (look: MiniLook) => void): () => void
  setLook(change: Partial<MiniLook>): void
  /** Whether the pointer's over the window (without a frame, the page doesn't hear of one over
   * the parts the window's moved by). */
  onPointer(listener: (over: boolean) => void): () => void
  showApp(): void
}

/** The desktop app's bridge, when Play's in the app (and the app's new enough). */
export function nativeBridge(): NativeBridge | null {
  const native = (window as { humpback?: { native?: NativeBridge } }).humpback?.native
  return native && typeof native.version === 'number' && native.version >= 1 ? native : null
}

/** How the person signed in rates (You → Profile → Ratings): halves when nobody is. */
export function scaleFrom(qc: QueryClient): RatingScale {
  const me = qc.getQueryData<{ preferences?: { ratings?: Partial<RatingScale> | null } | null } | null>(keys.me)
  const chosen = me?.preferences?.ratings
  return { scale: chosen?.scale ?? HALF_STARS.scale, like: chosen?.like ?? HALF_STARS.like }
}

/** The DJ on now: a station's own (its "none" is none), or the guest DJ. */
function djOn(s: PlayerState): string | null {
  if (s.station) return s.station.spec.dj === 'none' ? null : s.station.spec.dj
  return s.guestDj
}

/** The DJ last on (what turning it on again brings back), this session. */
let lastDj: string | null = null

/** What's playing, as the app wants it (null: nothing). */
export function nowPlayingForApp(scale: RatingScale = HALF_STARS): NowPlayingForApp | null {
  const s = getPlayerState()
  const item = current()
  if (!item || s.libraryId === null) return null
  const cover = imageUrl(s.libraryId, item.thumb, 256)
  const whole = (address: string | null) => (address ? new URL(address, location.origin).href : null)
  const on = djOn(s)
  if (on) lastDj = on
  return {
    key: String(item.item_id),
    title: item.title,
    artist: item.artist ?? null,
    album: item.album ?? null,
    cover: whole(cover),
    playing: s.status === 'playing',
    rating: item.user_rating ?? null,
    scale: scale.scale,
    like: scale.like,
    time: { position: s.position, duration: s.duration, at: Date.now() },
    dj: { on, last: lastDj ?? preferredGuestDj(), station: s.station !== null },
    can: { previous: canGoBack(), next: canSkip() },
    upNext: s.items.slice(s.index + 1, s.index + 1 + UP_NEXT).map((x) => ({
      id: x.item_id,
      title: x.title,
      artist: x.artist ?? null,
      cover: whole(imageUrl(s.libraryId!, x.thumb, UP_NEXT_COVER)),
    })),
  }
}

/** The same as what the app was last told, but for the time having run on as it does: then
 * `now` keeps the time it was told (so the app isn't told every second). */
export function steadyTime(now: NowPlayingForApp | null, told: NowPlayingForApp | null): NowPlayingForApp | null {
  if (!now || !told || now.key !== told.key || now.playing !== told.playing) return now
  const ran = now.playing ? (now.time.at - told.time.at) / 1000 : 0
  const close = Math.abs(told.time.position + ran - now.time.position) < 1.5 && Math.abs(told.time.duration - now.time.duration) < 1
  return close ? { ...now, time: told.time } : now
}

/** Go to one of the app's pages. */
type Go = (path: string) => void

/** Connect Play to the desktop app, if it's in it: returns how to disconnect. */
export function connectNative(qc: QueryClient, goTo: Go = () => undefined): () => void {
  const native = nativeBridge()
  if (!native) return () => undefined
  let said = ''
  let told: NowPlayingForApp | null = null
  const tell = () => {
    const now = steadyTime(nowPlayingForApp(scaleFrom(qc)), told)
    // (The player's state changes many times a second as it plays: the app hears of changes.)
    const words = JSON.stringify(now)
    if (words === said) return
    said = words
    told = now
    native.nowPlaying(now)
  }
  tell()
  const stopPlayer = subscribePlayer(tell)
  // (And when the person changes how they rate.)
  const stopScale = qc.getQueryCache().subscribe((event) => {
    if (event.query.queryKey[0] === keys.me[0]) tell()
  })
  const stopCommands = native.onCommand((command) => void run(command, qc, goTo))
  // Back and forward as a browser has them (the app's window doesn't), and Reload done here.
  const stopNavigation = connectAppNavigation(native)
  const stopBar = native.version >= 3 && native.titleBar ? drawTitleBar(native, native.titleBar) : () => undefined
  if (native.version >= 2) {
    const what: Handled[] = ['reload']
    if (native.version >= 3 && native.titleBar) what.push('titlebar')
    if (native.version >= 5) what.push('undo-rating')
    if (native.version >= 8) what.push('shared')
    native.handles?.(what)
  }
  // (Any other whole-page load in the app, the developer tools' say, carries on playing too.)
  window.addEventListener('pagehide', handOver)
  return () => {
    stopPlayer()
    stopScale()
    stopCommands()
    stopNavigation()
    stopBar()
    window.removeEventListener('pagehide', handOver)
  }
}

/** How long the page's colours take to change (the cover's, as tracks change): the app hears
 * of them once they've settled. */
const COLOURS_SETTLE = 2600

/** In the app, Play's header is the window's title bar: the window's buttons sit in it, and
 * the rest of it drags the window (index.css, `app-title-bar`). The app hears Play's colours
 * as they change, for its window buttons on Windows and Linux. Returns how to stop. */
export function drawTitleBar(native: NativeBridge, room: { left: number; right: number }): () => void {
  const root = document.documentElement
  root.classList.add('app-title-bar')
  root.style.setProperty('--app-bar-left', `${room.left}px`)
  root.style.setProperty('--app-bar-right', `${room.right}px`)
  let said = ''
  const tell = () => {
    const body = getComputedStyle(document.body)
    const colours = { background: body.backgroundColor, text: body.color }
    const words = JSON.stringify(colours)
    if (!colours.background || !colours.text || words === said) return
    said = words
    native.colours?.(colours)
  }
  tell()
  let settling = 0
  const changed = () => {
    window.clearTimeout(settling)
    settling = window.setTimeout(tell, COLOURS_SETTLE)
  }
  // (The theme and the colours are set on the page's root; a theme of your own, in its head.)
  const watch = new MutationObserver(changed)
  watch.observe(root, { attributes: true, attributeFilter: ['class', 'style', 'data-theme'] })
  watch.observe(document.head, { childList: true, subtree: true, characterData: true })
  const scheme = window.matchMedia?.('(prefers-color-scheme: dark)')
  scheme?.addEventListener?.('change', changed)
  return () => {
    watch.disconnect()
    scheme?.removeEventListener?.('change', changed)
    window.clearTimeout(settling)
    root.classList.remove('app-title-bar')
    root.style.removeProperty('--app-bar-left')
    root.style.removeProperty('--app-bar-right')
  }
}

/** Do what the app asks. */
export async function run(command: Command, qc: QueryClient, goTo: Go = () => undefined): Promise<void> {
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
      return rateCurrent(command, qc)
    case 'reload':
      return reloadPlay(qc, { fully: command.fully === true })
    case 'undo-rating':
      return undoRating(command.id, qc)
    case 'dj':
      return setDj(command.dj)
    case 'play-item':
      return jumpTo(command.id)
    case 'now-playing':
      return openNowPlaying()
    case 'shared':
      return openShared(command, goTo)
  }
}

/** A public link opened in the app: the album's page (a track's album), or the soniverse, when
 * it's in the library here; otherwise the link's own page, in a window of the app's. The server
 * here is always asked first, whatever address the link has: it can have several. */
async function openShared({ link, token }: { link: string; token: string }, goTo: Go) {
  try {
    const here = await unwrap(api.GET('/api/shares/here/{token}', { params: { path: { token } } }))
    if (here.kind === 'soniverse') return goTo('/library/soniverse')
    if (here.album_item_key !== null) return goTo(`/library/albums/${here.album_item_key}`)
  } catch {
    // (Not here, or not signed in: the link's page needs neither.)
  }
  nativeBridge()?.openLink?.(link)
}

/** Turn the DJ off (null), or on: a station's own, or the guest DJ. A DJ this Play doesn't know
 * does nothing. */
async function setDj(dj: string | null) {
  if (getPlayerState().station) {
    const chosen = dj === null ? 'none' : OUR_DJS.find((d) => d === dj)
    if (chosen) await tuneStation({ dj: chosen })
  } else if (dj === null) {
    await setGuestDj(null)
  } else {
    const chosen = guestDjOf(dj)
    if (chosen) await setGuestDj(chosen)
  }
}

/** "★★★½" for a rating of 7 (0 to 10), "liked" or "disliked" to someone who rates with likes,
 * or null for none. */
function ratingWords(rating: number | null, scale: RatingScale): string | null {
  if (!rating) return null
  if (scale.scale === 'thumbs') return liked(rating) ? 'liked' : 'disliked'
  return '★'.repeat(Math.floor(rating / 2)) + (rating % 2 ? '½' : '')
}

/** The shortcuts' ratings the app may ask to undo, by the app's id (the latest few). */
const rated = new Map<number, { libraryId: number; itemKey: number; title: string }>()
const KEEP_RATED = 20

/** The rating the app asked for: (6) `rating` as the person rates, or an older app's whole stars;
 * null for nonsense. */
function ratingOf({ stars, rating }: { stars: number; rating?: number }): number | null {
  if (typeof rating === 'number') return Number.isInteger(rating) && rating >= 1 && rating <= 10 ? rating : null
  return Number.isInteger(stars) && stars >= 1 && stars <= 5 ? stars * 2 : null
}

/** Rate the track playing (from a shortcut, say), and say so in the bar. */
async function rateCurrent(command: { stars: number; rating?: number; id?: number }, qc: QueryClient) {
  const s = getPlayerState()
  const item = current()
  const rating = ratingOf(command)
  const id = command.id
  if (!item || s.libraryId === null || rating === null) return
  try {
    await unwrap(
      api.POST('/api/libraries/{library_id}/ratings', {
        params: { path: { library_id: s.libraryId } },
        body: { item_key: item.item_key, rating },
      }),
    )
    setItemRating(item.item_key, rating)
    void qc.invalidateQueries({ queryKey: libraryKeys.library(s.libraryId) })
    showNote(`${item.title}: ${ratingWords(rating, scaleFrom(qc))}`)
    if (typeof id === 'number') {
      rated.set(id, { libraryId: s.libraryId, itemKey: item.item_key, title: item.title })
      for (const old of rated.keys()) if (rated.size > KEEP_RATED) rated.delete(old)
    }
  } catch (error) {
    showNote(`Couldn’t rate ${item.title}: ${errorMessage(error)}`)
  }
}

/** Put back the rating a shortcut changed (once), and say so in the bar. */
async function undoRating(id: number, qc: QueryClient) {
  const was = rated.get(id)
  if (!was) return
  rated.delete(id)
  try {
    const back = await unwrap(
      api.POST('/api/libraries/{library_id}/ratings/{item_key}/undo', {
        params: { path: { library_id: was.libraryId, item_key: was.itemKey } },
      }),
    )
    setItemRating(was.itemKey, back.user_rating ?? null)
    void qc.invalidateQueries({ queryKey: libraryKeys.library(was.libraryId) })
    const words = ratingWords(back.user_rating ?? null, scaleFrom(qc))
    showNote(words ? `${was.title}: back to ${words}` : `${was.title}: no rating`)
  } catch (error) {
    showNote(`Couldn’t undo the rating of ${was.title}: ${errorMessage(error)}`)
  }
}
