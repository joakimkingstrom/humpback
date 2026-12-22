import type { QueryClient } from '@tanstack/react-query'
import { api, errorMessage, unwrap } from '../api/client'
import { keys } from '../api/hooks'
import { imageUrl, libraryKeys } from '../api/library'
import { connectAppNavigation, type AppHistory } from '../appNavigation'
import { liked, STARS as HALF_STARS, type RatingScale } from '../components/ratingScale'
import { reloadPlay } from '../reload'
import { current, getPlayerState, handOver, moar, next, previous, setItemRating, showNote, subscribePlayer, toggle } from './engine'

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
}

type NativeBridge = {
  version: number
  platform: string
  app: string
  nowPlaying(now: NowPlayingForApp | null): void
  onCommand(listener: (command: Command) => void): () => void
  /** (2) Whether the window can go back and forward, now and as it changes. */
  onHistory?(listener: (history: AppHistory) => void): () => void
  /** (2) Tell the app what Play does itself when asked; (3) and that it draws the title bar;
   * (5) and that it can undo a shortcut's rating. */
  handles?(what: ('reload' | 'titlebar' | 'undo-rating')[]): void
  /** (2) Whether a two-finger swipe goes back and forward (macOS's setting). */
  twoFingerSwipe?: boolean
  /** (3) The room the window's buttons take at the top's left and right, once Play draws the
   * title bar (null: the window has its usual one). */
  titleBar?: { left: number; right: number } | null
  /** (3) Play's colours, for the window buttons' strip on Windows and Linux. */
  colours?(colours: { background: string; text: string }): void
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

/** What's playing, as the app wants it (null: nothing). */
export function nowPlayingForApp(scale: RatingScale = HALF_STARS): NowPlayingForApp | null {
  const s = getPlayerState()
  const item = current()
  if (!item || s.libraryId === null) return null
  const cover = imageUrl(s.libraryId, item.thumb, 256)
  return {
    key: String(item.item_id),
    title: item.title,
    artist: item.artist ?? null,
    album: item.album ?? null,
    cover: cover ? new URL(cover, location.origin).href : null,
    playing: s.status === 'playing',
    rating: item.user_rating ?? null,
    scale: scale.scale,
    like: scale.like,
  }
}

/** Connect Play to the desktop app, if it's in it: returns how to disconnect. */
export function connectNative(qc: QueryClient): () => void {
  const native = nativeBridge()
  if (!native) return () => undefined
  let said = ''
  const tell = () => {
    const now = nowPlayingForApp(scaleFrom(qc))
    // (The player's state changes many times a second as it plays: the app hears of changes.)
    const words = JSON.stringify(now)
    if (words === said) return
    said = words
    native.nowPlaying(now)
  }
  tell()
  const stopPlayer = subscribePlayer(tell)
  // (And when the person changes how they rate.)
  const stopScale = qc.getQueryCache().subscribe((event) => {
    if (event.query.queryKey[0] === keys.me[0]) tell()
  })
  const stopCommands = native.onCommand((command) => void run(command, qc))
  // Back and forward as a browser has them (the app's window doesn't), and Reload done here.
  const stopNavigation = connectAppNavigation(native)
  const stopBar = native.version >= 3 && native.titleBar ? drawTitleBar(native, native.titleBar) : () => undefined
  if (native.version >= 2) {
    const what: ('reload' | 'titlebar' | 'undo-rating')[] = ['reload']
    if (native.version >= 3 && native.titleBar) what.push('titlebar')
    if (native.version >= 5) what.push('undo-rating')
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
      return rateCurrent(command, qc)
    case 'reload':
      return reloadPlay(qc, { fully: command.fully === true })
    case 'undo-rating':
      return undoRating(command.id, qc)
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
