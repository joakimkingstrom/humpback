import { useSyncExternalStore } from 'react'

/**
 * Back and forward in the desktop app, the way a browser has them. A browser does all this
 * itself (and doing it again here would go back twice), so it's only for Play in the app's
 * window (see player/native.ts):
 *
 * - keys: ⌘← and ⌘→ on a Mac, Alt+← and Alt+→ elsewhere, and a keyboard's own Back and Forward
 *   keys (⌘[ and ⌘] are the app menu's);
 * - a mouse's back and forward buttons;
 * - a two-finger swipe sideways on a trackpad, with an arrow at the window's edge that fills as
 *   it goes (when macOS is set to swipe between pages that way; three-finger swipes are the
 *   app's);
 * - the header's back and forward buttons (`useAppHistory` says when there's somewhere to go).
 */

export type Where = 'back' | 'forward'
export type AppHistory = { back: boolean; forward: boolean }
/** A swipe under way: which way, and how far towards going (1: it goes). */
export type Swipe = { to: Where; progress: number } | null

let history: AppHistory = { back: false, forward: false }
let swipe: Swipe = null
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}

/** Whether there's somewhere to go back and forward to. */
export function useAppHistory(): AppHistory {
  return useSyncExternalStore(subscribe, () => history)
}

/** The swipe under way, if one is. */
export function useSwipe(): Swipe {
  return useSyncExternalStore(subscribe, () => swipe)
}

export function go(where: Where) {
  if (where === 'back') window.history.back()
  else window.history.forward()
}

/** Where a key press goes, if it's one of a browser's back and forward keys. */
export function keyTo(e: Pick<KeyboardEvent, 'key' | 'metaKey' | 'altKey' | 'ctrlKey' | 'shiftKey'>, mac: boolean): Where | null {
  if (e.key === 'BrowserBack') return 'back'
  if (e.key === 'BrowserForward') return 'forward'
  const arrow: Where | null = e.key === 'ArrowLeft' ? 'back' : e.key === 'ArrowRight' ? 'forward' : null
  if (!arrow || e.shiftKey || e.ctrlKey) return null
  return (mac ? e.metaKey && !e.altKey : e.altKey && !e.metaKey) ? arrow : null
}

/** Typing, or moving something with the arrow keys: the keys are theirs (⌘← goes to the start of
 * the line there). */
export function keysAreTaken(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable || target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) return true
  if (target instanceof HTMLInputElement) return !['button', 'checkbox', 'radio', 'submit', 'reset', 'image'].includes(target.type)
  return Boolean(target.closest('[role="slider"], [role="textbox"]'))
}

/** A mouse's back and forward buttons (the fourth and fifth). */
export function buttonTo(button: number): Where | null {
  return button === 3 ? 'back' : button === 4 ? 'forward' : null
}

/** How far a swipe goes (in a trackpad's pixels) before it goes back or forward. */
export const SWIPE_DISTANCE = 160
/** A pause this long between wheel events ends a swipe. */
const GESTURE_GAP_MS = 250
/** Movement before a swipe is told from a scroll. */
const DECIDE_AFTER = 8

type Gesture = {
  last: number
  /** Whether it's a swipe (null: not told yet). */
  mine: boolean | null
  across: number
  down: number
  /** Sideways movement so far, signed, while it's being told. */
  pending: number
  to: Where
  /** How far it's gone the way it goes. */
  sum: number
  gone: boolean
}

/**
 * A two-finger swipe, from the wheel events a trackpad sends. A gesture is a swipe only if it
 * starts sideways, on nothing that scrolls sideways itself or has taken the event (the album
 * flow, a row swiped away), and isn't a pinch. Fingers moving right go back, as in Safari.
 */
export function swipeTracker(onSwipe: (swipe: Swipe) => void, onGo: (where: Where) => void) {
  let g: Gesture | null = null
  let timer = 0
  const end = () => {
    g = null
    onSwipe(null)
  }
  return (
    e: Pick<WheelEvent, 'deltaX' | 'deltaY' | 'deltaMode' | 'ctrlKey' | 'timeStamp' | 'defaultPrevented'>,
    scrollsSideways: boolean,
  ) => {
    window.clearTimeout(timer)
    timer = window.setTimeout(end, GESTURE_GAP_MS)
    if (!g || e.timeStamp - g.last > GESTURE_GAP_MS)
      g = { last: e.timeStamp, mine: null, across: 0, down: 0, pending: 0, to: 'back', sum: 0, gone: false }
    g.last = e.timeStamp
    const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? window.innerWidth : 1
    const dx = e.deltaX * unit
    if (g.mine === null) {
      if (e.ctrlKey || e.defaultPrevented || scrollsSideways) {
        g.mine = false
        return
      }
      g.across += Math.abs(dx)
      g.down += Math.abs(e.deltaY * unit)
      g.pending += dx
      if (g.across + g.down < DECIDE_AFTER) return
      g.mine = g.across > g.down * 1.5
      if (!g.mine) return
      g.to = g.pending < 0 ? 'back' : 'forward'
      g.sum = Math.abs(g.pending)
    } else if (!g.mine) return
    else g.sum = Math.max(0, g.sum + (g.to === 'back' ? -dx : dx))
    if (g.gone) return
    const progress = Math.min(1, g.sum / SWIPE_DISTANCE)
    onSwipe({ to: g.to, progress })
    if (progress >= 1) {
      g.gone = true
      onGo(g.to)
    }
  }
}

/** Whether something under the pointer scrolls sideways itself (a row of tiles, say). */
export function scrollsSideways(target: EventTarget | null): boolean {
  let el = target instanceof Element ? target : null
  while (el && el !== document.body && el !== document.documentElement) {
    if (el.scrollWidth > el.clientWidth + 1) {
      const overflow = getComputedStyle(el).overflowX
      if (overflow === 'auto' || overflow === 'scroll') return true
    }
    el = el.parentElement
  }
  return false
}

type Bridge = {
  platform: string
  version: number
  onHistory?: (listener: (history: AppHistory) => void) => () => void
  twoFingerSwipe?: boolean
}

/** Turn it all on, in the desktop app: returns how to turn it off. */
export function connectAppNavigation(native: Bridge): () => void {
  const mac = native.platform === 'darwin'
  const onKey = (e: KeyboardEvent) => {
    if (e.defaultPrevented || keysAreTaken(e.target)) return
    const where = keyTo(e, mac)
    if (!where) return
    e.preventDefault()
    go(where)
  }
  // (The press too, so nothing else takes the button; the release goes.)
  const onDown = (e: MouseEvent) => {
    if (buttonTo(e.button)) e.preventDefault()
  }
  const onUp = (e: MouseEvent) => {
    const where = buttonTo(e.button)
    if (!where) return
    e.preventDefault()
    go(where)
  }
  const track = swipeTracker((s) => {
    swipe = s
    emit()
  }, go)
  const onWheel = (e: WheelEvent) => track(e, scrollsSideways(e.target))
  window.addEventListener('keydown', onKey)
  window.addEventListener('mousedown', onDown)
  window.addEventListener('mouseup', onUp)
  if (native.twoFingerSwipe ?? true) window.addEventListener('wheel', onWheel, { passive: true })

  // Where it can go: the app says (bridge 2). An older one doesn't, so both stay on offer.
  let stopHistory: () => void = () => undefined
  if (native.version >= 2 && native.onHistory)
    stopHistory = native.onHistory((h) => {
      history = { back: Boolean(h.back), forward: Boolean(h.forward) }
      emit()
    })
  else {
    history = { back: true, forward: true }
    emit()
  }
  return () => {
    window.removeEventListener('keydown', onKey)
    window.removeEventListener('mousedown', onDown)
    window.removeEventListener('mouseup', onUp)
    window.removeEventListener('wheel', onWheel)
    stopHistory()
  }
}
