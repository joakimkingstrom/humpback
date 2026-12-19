import { useEffect, useRef, useState, type CSSProperties, type DragEvent, type PointerEvent as ReactPointerEvent } from 'react'

/**
 * Swiping a row away (the queue's, the sidebar's): right takes it off, and left, where a row
 * has it, pins it. What decides is the way you're moving as you let go, not how far it's gone:
 * the row follows you, stays where it is while you stop, and goes only if you let go moving
 * that way. Stop first, or move back, and it slides back into place.
 *
 * A finger, a mouse (pressed and dragged) and a trackpad (sideways wheel events) each come in
 * their own way, and a trackpad can't say when your fingers leave it: there, letting go while
 * moving is told by the glide that follows (shrinking steps: the system's inertia), and the
 * speed it began at, against the swipe's fastest. Without a glide the row waits for your next
 * move (the pointer, a click, a key, or a while) and goes back. (Tuned in a mockup, 19 Dec.)
 */

export const SWIPE = {
  /** Movement before a press becomes a swipe (px). */
  start: 10,
  /** How many times more sideways than up or down a swipe has to be. */
  lock: 2,
  /** It has to have gone this far to go (px). */
  least: 40,
  /** Movement that shows which way it's going (px): a finger wobbles as it lifts. */
  way: { touch: 4, other: 1 },
  /** Not moving this long before letting go is stopping (a finger or the mouse, ms). */
  still: 250,
  /** Kept for telling which way it's going (ms). */
  history: 600,
  /** A glide: its first step at least this fast (px/ms), shrinking for this long (ms). */
  glideSpeed: 0.85,
  glideFor: 150,
  /** A glide counts as letting go only if it began at this share of the swipe's fastest. */
  liftShare: 0.85,
  /** Decide this long into a glide (ms); or when nothing's come for `faded` (ms). */
  decideAfter: 60,
  faded: 60,
  /** Without a glide: the pointer moving this far (px), or this long (ms), lets go. */
  waitMove: 8,
  waitLongest: 2000,
  /** A scroll up or down this long (px), on the row, lets go too (less is a swipe's wobble). */
  upDown: 12,
  /** Wheel events within this long of each other, after one goes, are its glide (ms). */
  quiet: 50,
  /** A trackpad that's never glided here (inertia off, say): a share of the row's width is
   * the line, without one. */
  line: 0.35,
  /** Back into place; sliding out across the whole width; the gap closing (ms). */
  snap: 250,
  slide: 200,
  close: 180,
} as const

/** Whether fingers come as touch events here (then they're what a finger's swipe goes by). */
export const TOUCH_EVENTS = typeof window !== 'undefined' && 'ontouchstart' in window

// --- deciding (no DOM: tested on its own) -------------------------------------------------------

/** Where it was, and when ([ms, px]); with the way it last moved, and when it last did. */
export type Track = { points: [number, number][]; lastWay: number; movedAt: number }

/** A swipe's track, from where it starts (0, now). */
export const newTrack = (t = performance.now()): Track => ({ points: [[t, 0]], lastWay: 0, movedAt: t })

/** A position, at `t`. */
export function note(track: Track, t: number, x: number) {
  const prev = track.points[track.points.length - 1]
  if (!prev || Math.abs(x - prev[1]) >= 0.5) {
    if (prev) track.lastWay = Math.sign(x - prev[1])
    track.movedAt = t
  }
  track.points.push([t, x])
  while (track.points.length > 2 && t - track.points[0][0] > SWIPE.history) track.points.shift()
}

/** The latest movement (px, signed): back from the last position to the nearest at least `need`
 * away, so turning back shows at once and a wobble doesn't. */
export function latest(track: Track, need: number): number {
  const p = track.points
  const end = p[p.length - 1]
  if (!end) return 0
  for (let i = p.length - 2; i >= 0; i--) {
    const d = end[1] - p[i][1]
    if (Math.abs(d) >= need) return d
  }
  return end[1] - p[0][1]
}

export type LetGo =
  /** A finger lifted, the mouse let go (`at`: when, ms). */
  | { by: 'touch' | 'mouse'; at: number }
  /** A trackpad, with a glide from near its fastest: fingers lifted while moving. */
  | { by: 'glide' }
  /** A trackpad without one: stopped first. `line`: where it goes anyway (no glides here). */
  | { by: 'trackpad'; line: number | null }

/** Whether letting go of a row `x` px along does it. */
export function decides(x: number, track: Track, how: LetGo): boolean {
  if (Math.abs(x) < SWIPE.least) return false
  const way = Math.sign(x)
  if (how.by === 'trackpad') return how.line !== null && Math.abs(x) >= how.line
  if (how.by === 'glide') return Math.sign(latest(track, SWIPE.way.other)) === way
  if (how.at - track.movedAt >= SWIPE.still) return false
  const need = how.by === 'touch' ? SWIPE.way.touch : SWIPE.way.other
  const moved = latest(track, need)
  return Math.abs(moved) >= need && Math.sign(moved) === way
}

/** A trackpad's steps: when (ms) and how far (px, signed). */
export type Step = { t: number; d: number }

/** The glide at the end of `steps` (back from the last, while each is no smaller than the one
 * after it, the same way): where it begins, the speed it began at (`lift`, px/ms), the swipe's
 * fastest the same way (`peak`), and how long it's gone on (ms). Speeds, not steps: on a fast
 * screen steps come twice as often, each half the size. */
export function glideOf(steps: Step[]): { from: number; lift: number; peak: number; span: number } {
  const n = steps.length
  if (!n) return { from: 0, lift: 0, peak: 0, span: 0 }
  const way = Math.sign(steps[n - 1].d)
  let i = n - 1
  while (i > 0 && Math.sign(steps[i - 1].d) === way && Math.abs(steps[i - 1].d) >= Math.abs(steps[i].d)) i--
  const gap = typicalGap(steps)
  const fastest = Math.max(0, ...steps.filter((s) => Math.sign(s.d) === way).map((s) => Math.abs(s.d)))
  return { from: i, lift: Math.abs(steps[i].d) / gap, peak: fastest / gap, span: steps[n - 1].t - steps[i].t }
}

/** How often the steps come (ms): the middle of the last few gaps. */
function typicalGap(steps: Step[]): number {
  const gaps = steps
    .slice(-12)
    .map((s, i, all) => (i ? s.t - all[i - 1].t : 0))
    .slice(1)
    .sort((a, b) => a - b)
  const middle = gaps.length ? gaps[Math.floor(gaps.length / 2)] : 16
  return Math.min(40, Math.max(4, middle || 16))
}

/** Whether the steps end in a glide: shrinking for long enough, from a fast enough start, and
 * clearly smaller now. */
export function gliding(steps: Step[]): boolean {
  const g = glideOf(steps)
  const first = steps[g.from]
  const last = steps[steps.length - 1]
  if (!first || g.span < SWIPE.glideFor) return false
  return g.lift >= SWIPE.glideSpeed && Math.abs(last.d) < Math.abs(first.d) * 0.8
}

/** Whether a glide began near the swipe's fastest: lifted while moving, not slowed down first. */
export function liftedAtSpeed(steps: Step[]): boolean {
  const g = glideOf(steps)
  return g.peak > 0 && g.lift >= g.peak * SWIPE.liftShare
}

/** A wheel event's sideways and up-or-down movement in pixels (from lines and pages too). */
export function wheelPixels(e: Pick<WheelEvent, 'deltaX' | 'deltaY' | 'deltaMode'>, page: number): [number, number] {
  const k = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? page : 1
  return [e.deltaX * k, e.deltaY * k]
}

// --- the swipe ------------------------------------------------------------------------------------

/** Once a trackpad's glided here, one that doesn't has stopped first. Before, it may never
 * glide (inertia off): then it goes by a line. Kept, so it's known from the start next time. */
const GLIDES = 'humpback-trackpad-glides'
let glideSeen = (() => {
  try {
    return localStorage.getItem(GLIDES) === '1'
  } catch {
    return false
  }
})()
function sawGlide() {
  if (glideSeen) return
  glideSeen = true
  try {
    localStorage.setItem(GLIDES, '1')
  } catch {
    // (Not kept: known again at the next glide.)
  }
}
/** Per list: wheel events before this (ms) are the glide of a swipe that's gone. */
const quietUntil = new Map<string, number>()

const reducedMotion = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true

/**
 * A finger's sideways swipe on `el`, by touch events. Not pointer events: on an iPad a finger's
 * pointer is cancelled as soon as the list it's in could scroll (the queue or the sidebar with
 * enough in it), though the finger goes sideways, and the swipe never started. Touch events keep
 * coming. `move` gets how far it's gone (px, left is negative) once it's sideways, `end` where
 * it was let go; a finger going up or down is left to scroll.
 */
function onTouchSwipe(el: HTMLElement, to: { move: (dx: number) => void; end: (dx: number) => void; cancel: () => void }): () => void {
  let at: { id: number; x: number; y: number; on: boolean } | null = null
  const mine = (e: TouchEvent) => (at ? [...e.changedTouches].find((t) => t.identifier === at!.id) : undefined)
  const cancel = () => {
    if (at?.on) to.cancel()
    at = null
  }
  const start = (e: TouchEvent) => {
    if (e.touches.length !== 1) return cancel() // (a second finger: not a swipe)
    const t = e.changedTouches[0]
    at = { id: t.identifier, x: t.clientX, y: t.clientY, on: false }
  }
  const move = (e: TouchEvent) => {
    const t = mine(e)
    if (!t || !at) return
    const dx = t.clientX - at.x
    const dy = t.clientY - at.y
    if (!at.on) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE.start) return
      if (Math.abs(dx) < Math.abs(dy) * SWIPE.lock) return void (at = null) // (scrolling)
      at.on = true
    }
    if (e.cancelable) e.preventDefault() // (the list stays where it is while the row moves)
    to.move(dx)
  }
  const end = (e: TouchEvent) => {
    const t = mine(e)
    if (!t || !at) return
    const was = at
    at = null
    if (was.on) to.end(t.clientX - was.x)
  }
  el.addEventListener('touchstart', start, { passive: true })
  el.addEventListener('touchmove', move, { passive: false })
  el.addEventListener('touchend', end)
  el.addEventListener('touchcancel', cancel)
  return () => {
    el.removeEventListener('touchstart', start)
    el.removeEventListener('touchmove', move)
    el.removeEventListener('touchend', end)
    el.removeEventListener('touchcancel', cancel)
  }
}

/** Dragging the row up or down instead (with a mouse or a pen: a finger scrolls): where it's
 * held, then each move, then let go. */
export type Upright = { start: () => void; move: (row: Element, y: number) => void; drop: () => void; cancel: () => void }

/** What letting go does: `right` (takes it off), `left` (pins it, say). */
export type Ends = { right?: () => void; left?: () => void }

/**
 * Swipe a row away. `slot` goes on what holds the row and the strips behind it (it closes up
 * once the row's gone, with `slotStyle`); `ref` on the row itself, with `handlers` and
 * `rowStyle`. `offset` says which strip shows (above 0: the right one). `list` names the list
 * it's in, so a swipe's glide doesn't carry on into the next row. With `upright`, a mouse
 * dragging it up or down moves it instead. Neither is a click (`swiped()` says so, for the
 * row's click handler).
 */
export function useSwipeAway<T extends HTMLElement, S extends HTMLElement = HTMLElement>(
  ends: Ends,
  { enabled = true, upright = null, list = 'list' }: { enabled?: boolean; upright?: Upright | null; list?: string } = {},
) {
  const [offset, setOffset] = useState(0)
  // How the row moves: following you, back into place, or out (each over `ms`).
  const [motion, setMotion] = useState<{ kind: 'follow' | 'back' | 'out'; ms: number }>({ kind: 'back', ms: 0 })
  const [closing, setClosing] = useState<null | { height: number; shut: boolean }>(null)
  const row = useRef<T | null>(null)
  const slot = useRef<S | null>(null)
  const press = useRef<{ x: number; y: number; id: number; on: false | 'side' | 'up'; track: Track } | null>(null)
  const justSwiped = useRef(false)
  const endsNow = useRef(ends)
  const timers = useRef<number[]>([])
  useEffect(() => {
    endsNow.current = ends
  })
  useEffect(() => {
    const all = timers.current
    return () => all.forEach((t) => window.clearTimeout(t))
  }, [])
  const later = (ms: number, run: () => void) => void timers.current.push(window.setTimeout(run, ms))

  /** As far as it's moved, the ways it may go only. */
  const within = (x: number) => Math.max(endsNow.current.left ? -Infinity : 0, Math.min(endsNow.current.right ? Infinity : 0, x))
  const follow = (x: number) => {
    setMotion({ kind: 'follow', ms: 0 })
    setOffset(x)
  }
  const back = () => {
    setMotion({ kind: 'back', ms: reducedMotion() ? 0 : SWIPE.snap })
    setOffset(0)
  }
  /** Out it goes, then the gap closes, then it's done. */
  const go = (x: number) => {
    const done = x > 0 ? endsNow.current.right : endsNow.current.left
    if (!done) return back()
    const width = (row.current?.offsetWidth ?? 300) + 20
    if (reducedMotion()) {
      setMotion({ kind: 'out', ms: 0 })
      setOffset(Math.sign(x) * width)
      return done()
    }
    // (Sliding out takes `slide` for the whole width: only what's left, so a row already off
    // the side is gone at once.)
    const ms = Math.round((SWIPE.slide * Math.max(0, width - Math.abs(x))) / width)
    setMotion({ kind: 'out', ms })
    setOffset(Math.sign(x) * width)
    later(ms, () => {
      setClosing({ height: slot.current?.offsetHeight ?? 0, shut: false })
      requestAnimationFrame(() => requestAnimationFrame(() => setClosing((c) => c && { ...c, shut: true })))
      later(SWIPE.close, () => {
        done()
        // (Still here a while on, it didn't go after all, a failed request say: back it comes.)
        later(2000, () => {
          setClosing(null)
          setMotion({ kind: 'back', ms: 0 })
          setOffset(0)
        })
      })
    })
  }
  const letGo = (x: number, track: Track, how: LetGo) => (decides(x, track, how) ? go(x) : back())

  // A trackpad's sideways swipe: wheel events on the slot (once the row's moved from under the
  // pointer, they land on the strip, and they're still this swipe's), not passive, so the
  // browser's back gesture doesn't take them.
  useEffect(() => {
    const el = slot.current
    if (!el || !enabled) return
    type Wheeling = {
      x: number
      track: Track
      steps: Step[]
      gliding: boolean
      glideAt: number
      upDown: number
      timer: number
      stopWaiting: (() => void) | null
    }
    let w: Wheeling | null = null
    const finish = (lifted: boolean) => {
      if (!w) return
      const was = w
      w = null
      window.clearTimeout(was.timer)
      was.stopWaiting?.()
      const how: LetGo =
        lifted && liftedAtSpeed(was.steps)
          ? { by: 'glide' }
          : { by: 'trackpad', line: glideSeen ? null : (row.current?.offsetWidth ?? 300) * SWIPE.line }
      letGo(was.x, was.track, how)
    }
    /** Waiting for your next move: the pointer, a click, a key, a scroll elsewhere, or a while. */
    const wait = (now: Wheeling, from: { x: number; y: number }) => {
      now.stopWaiting?.()
      const moved = (ev: PointerEvent) => {
        if (Math.hypot(ev.clientX - from.x, ev.clientY - from.y) >= SWIPE.waitMove) finish(false)
      }
      const pressed = () => finish(false)
      const elsewhere = (ev: WheelEvent) => {
        if (w && el.contains(ev.target as Node)) {
          const [dx, dy] = wheelPixels(ev, el.offsetWidth)
          if (Math.abs(dx) > Math.abs(dy) * SWIPE.lock) return // (this swipe going on)
          w.upDown += Math.abs(dy)
          if (w.upDown < SWIPE.upDown) return // (its wobble)
        }
        finish(false)
      }
      document.addEventListener('pointermove', moved, true)
      document.addEventListener('pointerdown', pressed, true)
      document.addEventListener('keydown', pressed, true)
      document.addEventListener('wheel', elsewhere, true)
      const longest = window.setTimeout(() => finish(false), SWIPE.waitLongest)
      now.stopWaiting = () => {
        document.removeEventListener('pointermove', moved, true)
        document.removeEventListener('pointerdown', pressed, true)
        document.removeEventListener('keydown', pressed, true)
        document.removeEventListener('wheel', elsewhere, true)
        window.clearTimeout(longest)
        now.stopWaiting = null
      }
    }
    const wheel = (e: WheelEvent) => {
      const [dx, dy] = wheelPixels(e, el.offsetWidth)
      if (Math.abs(dx) <= Math.abs(dy) * SWIPE.lock) return
      e.preventDefault()
      const t = performance.now()
      if (t < (quietUntil.get(list) ?? 0)) {
        // (The glide of the swipe that's just gone: wait for it to stop.)
        quietUntil.set(list, t + SWIPE.quiet)
        return
      }
      const now: Wheeling = (w ??= {
        x: 0,
        track: newTrack(),
        steps: [],
        gliding: false,
        glideAt: 0,
        upDown: 0,
        timer: 0,
        stopWaiting: null,
      })
      window.clearTimeout(now.timer)
      now.x = within(now.x - dx)
      now.upDown = 0
      note(now.track, t, now.x)
      const step = { t, d: -dx }
      const prev = now.steps[now.steps.length - 1]
      now.steps.push(step)
      if (now.steps.length > 400) now.steps.shift()
      follow(now.x)
      // A glide is decided on a little way in: a step that grows again, or turns, before then
      // was your fingers slowing down, still on the trackpad.
      if (now.gliding && prev && (Math.sign(step.d) !== Math.sign(prev.d) || Math.abs(step.d) > Math.abs(prev.d) + 0.5)) {
        now.gliding = false
      }
      if (!now.gliding && gliding(now.steps)) {
        now.gliding = true
        now.glideAt = t
        sawGlide()
      }
      if (!now.gliding) return wait(now, { x: e.clientX, y: e.clientY })
      now.stopWaiting?.()
      if (t - now.glideAt >= SWIPE.decideAfter) {
        // (The rest of the glide is ignored, here and on the next row.)
        quietUntil.set(list, t + Math.max(SWIPE.quiet, 150))
        return finish(true)
      }
      now.timer = window.setTimeout(() => finish(true), SWIPE.faded)
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => {
      el.removeEventListener('wheel', wheel)
      if (w) {
        window.clearTimeout(w.timer)
        w.stopWaiting?.()
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, list])

  // A finger's swipe, by touch events (see `onTouchSwipe`).
  useEffect(() => {
    const el = row.current
    if (!el || !enabled || !TOUCH_EVENTS) return
    let track = newTrack()
    let over = false
    return onTouchSwipe(el, {
      move: (dx) => {
        const x = within(dx)
        note(track, performance.now(), x)
        follow(x)
        // (A tap of vibration, where there is one, as letting go would do it.)
        const would = decides(x, track, { by: 'touch', at: performance.now() })
        if (would && !over) navigator.vibrate?.(8)
        over = would
      },
      end: (dx) => {
        // (Not a tap, should one follow at once; often none does after a finger's swipe.)
        justSwiped.current = true
        window.setTimeout(() => (justSwiped.current = false), 400)
        letGo(within(dx), track, { by: 'touch', at: performance.now() })
        track = newTrack()
        over = false
      },
      cancel: () => {
        track = newTrack()
        over = false
        back()
      },
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled])

  const handlers = enabled
    ? {
        onPointerDown: (e: ReactPointerEvent) => {
          if (e.button !== 0 || (TOUCH_EVENTS && e.pointerType === 'touch')) return
          press.current = { x: e.clientX, y: e.clientY, id: e.pointerId, on: false, track: newTrack() }
        },
        onPointerMove: (e: ReactPointerEvent) => {
          const p = press.current
          if (!p || p.id !== e.pointerId) return
          const dx = e.clientX - p.x
          const dy = e.clientY - p.y
          if (!p.on) {
            if (Math.max(Math.abs(dx), Math.abs(dy)) < SWIPE.start) return
            if (Math.abs(dx) >= Math.abs(dy) * SWIPE.lock) p.on = 'side'
            else if (upright && e.pointerType !== 'touch') {
              p.on = 'up'
              upright.start()
            } else return void (press.current = null) // (scrolling)
            try {
              row.current?.setPointerCapture?.(e.pointerId)
            } catch {
              // (A pointer that's gone already: the swipe follows it anyway, while it's on the row.)
            }
          }
          if (p.on === 'up') return upright?.move(row.current ?? e.currentTarget, e.clientY)
          const x = within(dx)
          note(p.track, performance.now(), x)
          follow(x)
        },
        onPointerUp: (e: ReactPointerEvent) => {
          const p = press.current
          press.current = null
          if (!p?.on) return
          justSwiped.current = true
          if (p.on === 'up') upright?.drop()
          else letGo(within(e.clientX - p.x), p.track, { by: 'mouse', at: performance.now() })
        },
        onPointerCancel: (e: ReactPointerEvent) => {
          if (TOUCH_EVENTS && e.pointerType === 'touch') return // (its swipe goes by touch events)
          if (press.current?.on === 'up') upright?.cancel()
          press.current = null
          back()
        },
        // (Not the browser's own drag of its picture or text.)
        onDragStart: (e: DragEvent) => e.preventDefault(),
      }
    : {}

  const rowStyle: CSSProperties = {
    transform: offset ? `translateX(${offset}px)` : undefined,
    transition:
      motion.kind === 'follow' || !motion.ms
        ? undefined
        : `transform ${motion.ms}ms ${motion.kind === 'out' ? 'cubic-bezier(.3,.7,.4,1)' : 'cubic-bezier(.2,.9,.3,1.15)'}`,
  }
  const slotStyle: CSSProperties | undefined = closing
    ? {
        height: closing.shut ? 0 : closing.height,
        opacity: closing.shut ? 0 : 1,
        transition: `height ${SWIPE.close}ms ease, opacity ${SWIPE.close}ms ease`,
      }
    : undefined

  return {
    ref: row,
    slot,
    offset,
    handlers,
    rowStyle,
    slotStyle,
    /** Whether the click that follows was a swipe (and so not a click). */
    swiped: () => {
      const was = justSwiped.current
      justSwiped.current = false
      return was
    },
  }
}
