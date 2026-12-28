import { useSyncExternalStore } from 'react'
import type { OtherPlayer } from '../api/player'
import { showOthers } from './commands'
import * as engine from './engine'
import { nativeBridge } from './native'
import * as playingOn from './playingOn'
import { relayTo, type RelayedAction } from './relay'

/**
 * The mini window: a second, small window with just Now playing (pages/MiniPage.tsx), in any
 * size. The music stays in the window that opened it. That one tells it, on a BroadcastChannel,
 * what's playing and where; the mini window has the same controls, and hands what they're asked
 * back (player/relay.ts), so every press is done where the music is.
 *
 * It's one page, /mini, in the window each place can give it: in Chrome and Edge a
 * picture-in-picture window (over the others, the page in a frame in it), in the desktop app
 * its own window, else an ordinary small one.
 *
 * Each window that plays has a channel of its own (its id is in the page's address, and kept
 * over a reload, so it finds its mini window again).
 */

export type MiniState = {
  /** The player in the window that plays, and what's shown (another player's, while that's
   * controlled; null: the same). */
  own: engine.PlayerState
  shown: engine.PlayerState | null
  controlled: string | null
  others: OtherPlayer[]
}

type ToMini =
  | { type: 'state'; state: MiniState; sentAt: number }
  /** Only the places in the tracks changed. */
  | { type: 'at'; own: number; shown: number | null; sentAt: number }
  | { type: 'here' }
  | { type: 'gone' }
  | { type: 'close' }
  | { type: 'note-action' }
  | { type: 'saved' }

type FromMini =
  | { type: 'hello'; fresh: boolean }
  | { type: 'bye' }
  | { type: 'do'; action: RelayedAction; args: unknown[] }
  | { type: 'open'; path: string }
  | { type: 'note-action' }
  | { type: 'saved' }

const HELLO_MS = 2000
/** This long without a word from the mini window: it's closed (or hidden, and says so again). */
const GONE_MS = 7000
/** This many hellos without an answer: the window that plays is gone. */
const UNANSWERED = 4

const ID_KEY = 'humpback-mini-id'
const SIZE_KEY = 'humpback-mini-window'

/** This page's id: the one it had before a reload (kept only as it goes, so a copy of the tab
 * gets its own, and doesn't answer the same mini window). */
function kept(): string {
  const made = Math.random().toString(36).slice(2, 12)
  try {
    const before = sessionStorage.getItem(ID_KEY)
    sessionStorage.removeItem(ID_KEY)
    return before ?? made
  } catch {
    return made
  }
}

const open = (id: string) => (typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(`humpback-mini-${id}`))

// --- the window that plays ----------------------------------------------------------------

let id: string | null = null
const ownId = () => (id ??= kept())
let channel: BroadcastChannel | null = null
let seen = 0
/** 0: no mini window; else counts up as one opens or loads again, so it's told everything. */
let opened = 0
let count = 0
let pip: Window | null = null
let popup: Window | null = null
const listeners = new Set<() => void>()
const setOpened = (next: number) => {
  if (next === opened) return
  opened = next
  for (const l of listeners) l()
}

const tell = (message: ToMini) => channel?.postMessage(message)

/** What the mini window may ask for, done here. */
const ACTIONS: Record<RelayedAction, (...args: never[]) => unknown> = {
  cycleRepeat: engine.cycleRepeat,
  dismissError: engine.dismissError,
  goBack: engine.goBack,
  hideNote: engine.hideNote,
  moar: engine.moar,
  setGuestDj: engine.setGuestDj,
  setItemRating: engine.setItemRating,
  showError: engine.showError,
  showNote: (text: string, label: string | null) =>
    engine.showNote(text, label === null ? null : { label, run: () => tell({ type: 'note-action' }) }),
  stop: engine.stop,
  tuneStation: engine.tuneStation,
  control: playingOn.control,
  jumpTo: playingOn.jumpTo,
  moveMusicHere: playingOn.moveMusicHere,
  moveMusicTo: playingOn.moveMusicTo,
  moveQueueItem: playingOn.moveQueueItem,
  next: playingOn.next,
  previous: playingOn.previous,
  queueSongs: playingOn.queueSongs,
  removeWithUndo: playingOn.removeWithUndo,
  resumeSession: playingOn.resumeSession,
  seek: playingOn.seek,
  setVolume: playingOn.setVolume,
  start: playingOn.start,
  startItemRadio: playingOn.startItemRadio,
  startStation: playingOn.startStation,
  toggle: playingOn.toggle,
  toggleMute: playingOn.toggleMute,
  toggleShuffle: playingOn.toggleShuffle,
}

/** Answer the mini window (in Layout, once). `go` opens a page here; `saved` hears that
 * something was saved there. */
export function serveMini(go: (path: string) => void, saved: () => void): () => void {
  channel = open(ownId())
  if (!channel) return () => undefined
  const heard = ({ data }: MessageEvent<FromMini>) => {
    if (data.type === 'bye') {
      seen = 0
      return setOpened(0)
    }
    seen = Date.now()
    if (data.type === 'hello') {
      tell({ type: 'here' })
      if (!opened || data.fresh) setOpened(++count)
    } else if (data.type === 'do') void (ACTIONS[data.action] as (...args: unknown[]) => unknown)?.(...data.args)
    else if (data.type === 'open') {
      window.focus()
      go(data.path)
    } else if (data.type === 'note-action') engine.getPlayerState().noteAction?.run()
    else saved()
  }
  channel.addEventListener('message', heard)
  const timer = setInterval(() => opened && Date.now() - seen > GONE_MS && setOpened(0), 1000)
  const gone = () => {
    tell({ type: 'gone' })
    try {
      sessionStorage.setItem(ID_KEY, ownId())
    } catch {
      // (Not kept: the mini window closes.)
    }
  }
  window.addEventListener('pagehide', gone)
  return () => {
    clearInterval(timer)
    window.removeEventListener('pagehide', gone)
    channel?.close()
    channel = null
  }
}

/** Whether the mini window is open: 0, or a number that changes when it's to be told
 * everything again. */
export function useMiniOpen(): number {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => opened,
    () => 0,
  )
}

/** The player's state, as a message can carry it (a note's action stays here). */
const sendable = (s: engine.PlayerState): engine.PlayerState =>
  s.noteAction ? { ...s, noteAction: { label: s.noteAction.label } as engine.PlayerState['noteAction'] } : s

const same = (a: engine.PlayerState, b: engine.PlayerState) =>
  (Object.keys(b) as (keyof engine.PlayerState)[]).every((k) => k === 'position' || Object.is(a[k], b[k]))

/** What to tell the mini window, given what it was last told (null: nothing yet): everything, or
 * only the places in the tracks when nothing else changed. */
export function news(last: MiniState | null, next: MiniState): ToMini {
  const sentAt = Date.now()
  const shown = next.shown
  if (
    last &&
    last.controlled === next.controlled &&
    last.others === next.others &&
    same(last.own, next.own) &&
    (shown === null ? last.shown === null : last.shown !== null && same(last.shown, shown))
  )
    return { type: 'at', own: next.own.position, shown: shown?.position ?? null, sentAt }
  return { type: 'state', state: { ...next, own: sendable(next.own), shown: shown && sendable(shown) }, sentAt }
}

export function tellMini(message: ToMini) {
  tell(message)
}

type Pip = { requestWindow(options: { width: number; height: number }): Promise<Window> }

/** The mini window's size and place, as it was last left. */
type Bounds = { w: number; h: number; x?: number; y?: number }
export function keptBounds(): Bounds {
  try {
    const b = JSON.parse(localStorage.getItem(SIZE_KEY) ?? 'null') as Bounds | null
    if (b && b.w >= 120 && b.h >= 120) return b
  } catch {
    // (Nothing kept, or not as it should be.)
  }
  return { w: 340, h: 624 }
}

/** Open the mini window. (From a click: browsers open a window only then.) */
export async function openMini(): Promise<void> {
  const native = nativeBridge()
  if (native?.openMini) return native.openMini(ownId())
  const url = `/mini?with=${ownId()}`
  const { w, h, x, y } = keptBounds()
  const pictures = (window as { documentPictureInPicture?: Pip }).documentPictureInPicture
  if (pictures && !native) {
    try {
      pip = await pictures.requestWindow({ width: w, height: h })
      const frame = pip.document.createElement('iframe')
      frame.src = new URL(url, location.href).href
      frame.title = 'Now playing'
      frame.allow = 'fullscreen'
      frame.style.cssText = 'position:fixed;inset:0;width:100%;height:100%;border:0'
      pip.document.body.style.cssText = 'margin:0;background:#0b1c2c'
      pip.document.body.append(frame)
      pip.addEventListener('pagehide', () => {
        pip = null
        setOpened(0)
      })
      return
    } catch {
      pip = null // (Not allowed here: an ordinary window.)
    }
  }
  const at = x === undefined || y === undefined ? '' : `,left=${x},top=${y}`
  popup = window.open(url, 'humpback-mini', `popup,width=${w},height=${h}${at}`)
  if (!popup) engine.showNote('Your browser blocked the mini window. Allow pop-ups for this page, then try again.')
}

/** Close the mini window. */
export function closeMini() {
  tell({ type: 'close' })
  pip?.close()
  popup?.close()
  nativeBridge()?.closeMini?.()
  pip = popup = null
  setOpened(0)
}

// --- the mini window ------------------------------------------------------------------------

let up: BroadcastChannel | null = null
const ask = (message: FromMini) => up?.postMessage(message)

/** Open a page of the app in the window that plays, as this one only shows what's playing (null:
 * just bring that window forward). */
export function openInPlayer(path: string | null) {
  // (Browsers let a window bring forward the one that opened it, after a click.)
  ;(window.opener as Window | null)?.focus()
  nativeBridge()?.mini?.showApp()
  if (path !== null) ask({ type: 'open', path })
}

/** Something was saved here: the window that plays reads it again. */
export function savedInMini() {
  ask({ type: 'saved' })
}

/** What the button does of a note this window asked for (the window that plays shows it, and says
 * when it's pressed). */
let noteRun: (() => void) | null = null

/** Moved on to now: the place when it was said, and the time since. */
function placeNow(s: engine.PlayerState, at: number, sentAt: number, now = Date.now()): number {
  const t = at + (s.status === 'playing' ? Math.max(0, now - sentAt) / 1000 : 0)
  return s.duration ? Math.min(t, s.duration) : t
}

/** Follow the window that plays, and hand it what the controls here are asked. `ready` hears the
 * first word from it, `saved` that something was saved there, `gone` that it's closed. */
export function followPlayer(withId: string, on: { ready: () => void; saved: () => void; gone: () => void }): () => void {
  const ch = (up = open(withId))
  if (!ch) return () => undefined
  let last: MiniState | null = null
  let at = { own: 0, shown: 0 as number | null, sentAt: 0 }
  let unanswered = 0
  const show = () => {
    if (!last) return
    const label = last.own.noteAction?.label
    const own = {
      ...last.own,
      position: placeNow(last.own, at.own, at.sentAt),
      noteAction: label ? { label, run: () => ask({ type: 'note-action' }) } : null,
    }
    const shown = last.shown ? { ...last.shown, position: placeNow(last.shown, at.shown ?? 0, at.sentAt), noteAction: own.noteAction } : own
    engine.showState(own)
    playingOn.showPlayer(shown, last.controlled)
  }
  relayTo((action, args) => {
    if (action === 'showNote') {
      // (What a note's button does stays here: only its words go.)
      const button = args[1] as { label: string; run: () => void } | null | undefined
      noteRun = button?.run ?? null
      args = [args[0], button?.label ?? null]
    }
    ask({ type: 'do', action, args })
  })
  const heard = ({ data }: MessageEvent<ToMini>) => {
    unanswered = 0
    if (data.type === 'state') {
      const first = last === null
      if (data.state.others !== last?.others) showOthers(data.state.others)
      last = data.state
      at = { own: last.own.position, shown: last.shown?.position ?? null, sentAt: data.sentAt }
      show()
      if (first) on.ready()
    } else if (data.type === 'at') {
      at = { own: data.own, shown: data.shown, sentAt: data.sentAt }
      show()
    } else if (data.type === 'note-action') noteRun?.()
    else if (data.type === 'saved') on.saved()
    else if (data.type === 'close') on.gone()
    // (Closed, or loading again: if it's back, it answers the next hello.)
    else if (data.type === 'gone') unanswered = UNANSWERED - 2
  }
  ch.addEventListener('message', heard)
  let fresh = true
  const hello = () => {
    if (++unanswered > UNANSWERED) return on.gone()
    ask({ type: 'hello', fresh })
    fresh = false
  }
  hello()
  const helloTimer = setInterval(hello, HELLO_MS)
  // (Between words, the place moves on by itself: smooth while the other window is behind.)
  const tick = setInterval(() => last && (last.shown ?? last.own).status === 'playing' && show(), 250)
  const bye = () => ask({ type: 'bye' })
  window.addEventListener('pagehide', bye)
  return () => {
    bye()
    clearInterval(helloTimer)
    clearInterval(tick)
    window.removeEventListener('pagehide', bye)
    relayTo(null)
    ch.close()
    up = null
  }
}

/** Keep the window's size (and place, when it's a window of its own) for the next time. */
export function keepBounds() {
  const own = window.top === window
  const b: Bounds = { w: window.innerWidth, h: window.innerHeight, ...(own ? { x: window.screenX, y: window.screenY } : {}) }
  try {
    localStorage.setItem(SIZE_KEY, JSON.stringify(b))
  } catch {
    // (Not kept.)
  }
}
