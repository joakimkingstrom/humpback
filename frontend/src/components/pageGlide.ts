import { useEffect, useLayoutEffect, useRef, useState, type DependencyList, type RefObject } from 'react'

/**
 * Opening or closing a panel beside the page (the queue, About and lyrics) changes the page's
 * width in one go, not a little on every frame: the panel slides in or out on a layer of its
 * own, and what's on the page glides from where it was to where it is (Play's home: its widgets).
 * Laid out afresh on every frame, the page jumped as its cards rewrapped, and the browser dropped
 * frames remeasuring them.
 */
/** How long a panel or the sidebar takes to move, and what's on the page with it (ms). */
export const GLIDE_MS = 600
export const GLIDE_EASE = 'cubic-bezier(.2,.8,.2,1)'

/** The animations' clock (the time of the frame being drawn). */
function clock(): number {
  const t = typeof document !== 'undefined' ? document.timeline?.currentTime : null
  return typeof t === 'number' ? t : performance.now()
}
/** When the page's glide began, and for how long. */
let glideTime = { start: -Infinity, ms: 0 }
/** A panel is moving: what's on the page glides to its new place, for as long as it moves. */
export function glidePage(ms = GLIDE_MS) {
  glideTime = { start: clock(), ms }
}
/** How long the glide has left (ms; 0: none). */
function glideLeft(): number {
  return Math.max(0, glideTime.start + glideTime.ms - clock())
}
/**
 * Something moving with the page's glide, as if it began when the glide did: what's set off a
 * frame or two later (a card, once it's been laid out afresh) stays in step with the rest rather
 * than trailing it.
 */
function moveWithPage(keyframes: Keyframe[], el: HTMLElement, fill?: FillMode): Animation {
  const a = el.animate(keyframes, { duration: glideTime.ms, easing: GLIDE_EASE, fill })
  if (Number.isFinite(glideTime.start)) a.startTime = glideTime.start
  return a
}
function stillMotion(): boolean {
  return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches
}

/**
 * Something to the page's left changes its width at once (the sidebar narrowing or widening): it
 * goes from its old width to its new one, the page slides over from where it was in step with
 * it, and what's on the page glides as it does for a panel. Call it just before the change, and
 * what it returns once the page is laid out afresh.
 */
export function slidePage(ms: number, beside: HTMLElement | null): () => void {
  const area = document.querySelector<HTMLElement>('[data-page-area]')
  // (From where they're drawn now: they may be on their way already.)
  const was = area?.getBoundingClientRect().left
  const wide = beside?.getBoundingClientRect().width
  glidePage(ms)
  return () => {
    if (stillMotion()) return
    for (const el of [area, beside]) if (typeof el?.animate === 'function') el.getAnimations().forEach((a) => a.cancel())
    if (beside && wide !== undefined && typeof beside.animate === 'function') {
      const now = beside.getBoundingClientRect().width
      if (Math.abs(now - wide) >= 1) moveWithPage([{ width: `${wide}px` }, { width: `${now}px` }], beside)
    }
    if (!area || was === undefined || typeof area.animate !== 'function') return
    const dx = was - area.getBoundingClientRect().left
    if (Math.abs(dx) >= 1) slideArea(area, dx)
  }
}

/**
 * The page slides over (from `dx` to where it's laid out). Moved by a number index.css draws it
 * from (`[data-sliding]`), as the cards are, not by a transform the browser could move on its
 * own: that ran ahead of the sidebar and the cards while the page was being laid out afresh.
 */
function slideArea(area: HTMLElement, dx: number) {
  if (!glideReady()) {
    moveWithPage([{ transform: `translateX(${dx}px)` }, { transform: 'none' }], area)
    return
  }
  area.dataset.sliding = ''
  const slide = moveWithPage([{ '--page-slide': dx }, { '--page-slide': 0 }], area)
  const done = () => {
    if (!area.getAnimations().some((a) => a !== slide && a.playState === 'running')) delete area.dataset.sliding
  }
  slide.addEventListener('finish', done)
  slide.addEventListener('cancel', done)
}

type Place = { x: number; y: number; w: number; h: number }
/** Where a child is laid out in its list (its transform left out). */
const placeOf = (el: HTMLElement): Place => ({ x: el.offsetLeft, y: el.offsetTop, w: el.offsetWidth, h: el.offsetHeight })
const near = (a: Place, b: Place) =>
  Math.abs(a.x - b.x) < 1 && Math.abs(a.y - b.y) < 1 && Math.abs(a.w - b.w) < 1 && Math.abs(a.h - b.h) < 1
/** The four numbers a card's glide moves (index.css draws it from them: `[data-gliding]`), and
 * the one the page's slide does (`[data-sliding]`, the page's alone: not passed down). */
const GLIDE_PROPS = [
  ['--glide-x', '0', true],
  ['--glide-y', '0', true],
  ['--glide-sx', '1', true],
  ['--glide-sy', '1', true],
  ['--page-slide', '0', false],
] as const
let canGlide: boolean | null = null
/** The numbers registered, so they move smoothly (a browser without that: no glide). */
function glideReady(): boolean {
  if (canGlide !== null) return canGlide
  canGlide = typeof CSS !== 'undefined' && typeof CSS.registerProperty === 'function'
  if (canGlide) {
    for (const [name, initialValue, inherits] of GLIDE_PROPS) {
      try {
        CSS.registerProperty({ name, syntax: '<number>', inherits, initialValue })
      } catch {
        // (already registered: the page reloaded its code)
      }
    }
  }
  return canGlide
}

/**
 * A card glides from where and how big it was to where it's laid out. Its frame is drawn at the
 * size it's passing through, and what's in it the other way about, so the words and pictures keep
 * their size rather than being stretched: they show clipped by the frame until it's caught up.
 * One animation moves the numbers both are drawn from, so they never drift apart.
 */
function glideCard(card: HTMLElement, from: Place, to: Place, duration?: number): Animation {
  card.dataset.gliding = ''
  const frames = [
    { '--glide-x': from.x - to.x, '--glide-y': from.y - to.y, '--glide-sx': from.w / to.w, '--glide-sy': from.h / to.h },
    { '--glide-x': 0, '--glide-y': 0, '--glide-sx': 1, '--glide-sy': 1 },
  ]
  // (On from where it's drawn now, for what's left; or, at first, in step with the page.)
  const glide = duration ? card.animate(frames, { duration, easing: GLIDE_EASE }) : moveWithPage(frames, card)
  const done = () => {
    if (!card.getAnimations().some((a) => a !== glide && a.playState === 'running')) delete card.dataset.gliding
  }
  glide.addEventListener('finish', done)
  glide.addEventListener('cancel', done)
  return glide
}

/** Where each child of a list is laid out, by its name (its `data-<name>`). */
function placesIn(list: HTMLElement | null, name: string): Map<string, Place> {
  const places = new Map<string, Place>()
  for (const child of (list?.children ?? []) as HTMLCollectionOf<HTMLElement>) places.set(child.dataset[name] ?? '', placeOf(child))
  return places
}

/**
 * The children of a list (positioned, so they're placed in it) glide to their new places and
 * sizes when a panel moves. Each is laid out at its new size at once, and drawn from its old
 * place and size towards it. Each child is named by its `data-<name>`; `deps` are what moves
 * them otherwise (their order, their sizes), so the places they start from are kept up to date.
 */
export function useGlide(list: RefObject<HTMLElement | null>, name: string, deps: DependencyList) {
  const places = useRef(new Map<string, Place>())
  const moving = useRef(new Map<HTMLElement, Animation>())
  // (After the list's own changes: a widget moved, added or resized.)
  useLayoutEffect(() => {
    places.current = placesIn(list.current, name)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list, name, ...deps])
  useEffect(() => {
    const el = list.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const moved = () => {
      const left = glideLeft()
      if (!left || stillMotion() || !glideReady()) {
        places.current = placesIn(el, name)
        return
      }
      const box = el.getBoundingClientRect()
      for (const child of el.children as HTMLCollectionOf<HTMLElement>) {
        const id = child.dataset[name] ?? ''
        const to = placeOf(child)
        // Laid out again while gliding (a widget remeasured as it got its new room): on from
        // where it's drawn now.
        const running = moving.current.get(child)
        let from = places.current.get(id)
        if (running) {
          const r = child.getBoundingClientRect()
          from = { x: r.left - box.left, y: r.top - box.top, w: r.width, h: r.height }
          moving.current.delete(child)
          running.cancel()
        }
        places.current.set(id, to)
        if (!from || !to.w || !to.h || near(from, to)) continue
        const glide = glideCard(child, from, to, running ? Math.max(left, 200) : undefined)
        moving.current.set(child, glide)
        const done = () => {
          if (moving.current.get(child) === glide) moving.current.delete(child)
        }
        glide.addEventListener('finish', done)
      }
    }
    const watch = new ResizeObserver(moved)
    watch.observe(el)
    return () => watch.disconnect()
  }, [list, name])
}

/**
 * A panel beside the page (the queue, About and lyrics) slides in from the window's right edge as
 * it opens, and out to it as it closes, while the page takes its new width in one go. Closing, it
 * leaves the page's row (fixed where it was) so the page can widen under it as it goes: returns
 * true while it's on its way out, so it keeps its width and what's in it. A pinned panel to its
 * left moves along with it.
 */
export function useSlideBeside(on: boolean, aside: RefObject<HTMLElement | null>): boolean {
  const [leaving, setLeaving] = useState(false)
  const [was, setWas] = useState(on)
  if (on !== was) {
    setWas(on)
    setLeaving(!on && !stillMotion())
  }
  // (As it was last time: nothing moves as the page first comes, or when an effect runs twice.)
  const shown = useRef(on)
  const out = useRef<Animation | null>(null)
  useLayoutEffect(() => {
    if (shown.current === on) return
    shown.current = on
    const el = aside.current
    // (A leaving one comes back: it's put back in the row.)
    out.current?.cancel()
    out.current = null
    const r = el && !stillMotion() && el.offsetParent !== null ? el.getBoundingClientRect() : null
    if (!el || !r?.width) {
      // (Not shown, on a narrow window: gone at once.)
      if (!on) queueMicrotask(() => setLeaving(false))
      return
    }
    glidePage()
    // With a panel open to its right (About, beside the queue), it comes out from behind that
    // panel's edge, shown only in its own room, rather than passing under it from the window's
    // edge; and goes back behind it as it closes.
    let behind = false
    for (let s = el.nextElementSibling; s instanceof HTMLElement; s = s.nextElementSibling)
      if (s.classList.contains('side-panel') && s.offsetWidth > 1) behind = true
    const away = behind ? r.width : window.innerWidth - r.left
    const there = { transform: 'none', clipPath: 'inset(0 0 0 0)' }
    const gone = { transform: `translateX(${away}px)`, clipPath: behind ? `inset(0 ${r.width}px 0 0)` : 'inset(0 0 0 0)' }
    // The pinned panels to its left move over by its width.
    for (let s = el.previousElementSibling; s instanceof HTMLElement && s.classList.contains('side-panel'); s = s.previousElementSibling) {
      if (s.offsetWidth > 1) moveWithPage([{ transform: `translateX(${on ? r.width : -r.width}px)` }, { transform: 'none' }], s)
    }
    if (on) {
      moveWithPage([gone, there], el)
      return
    }
    // Out of the row, where it was, as it goes.
    Object.assign(el.style, { position: 'fixed', top: `${r.top}px`, left: `${r.left}px`, height: `${r.height}px` })
    const glide = moveWithPage([there, gone], el, 'forwards')
    out.current = glide
    glide.addEventListener('finish', () => {
      if (out.current !== glide) return
      out.current = null
      setLeaving(false)
    })
    glide.addEventListener('cancel', () => {
      for (const p of ['position', 'top', 'left', 'height'] as const) el.style.removeProperty(p)
    })
  }, [on, aside])
  // Gone: back in the row (at no width), its slide let go.
  useLayoutEffect(() => {
    if (!leaving && !on) {
      const el = aside.current
      out.current?.cancel()
      out.current = null
      if (el) for (const p of ['position', 'top', 'left', 'height'] as const) el.style.removeProperty(p)
      el?.getAnimations?.().forEach((a) => a.cancel())
    }
  }, [leaving, on, aside])
  return leaving
}
