import { useEffect, useRef, useState, type DragEvent, type PointerEvent as ReactPointerEvent } from 'react'

/** How far (of the row's width) a swipe has to go to take the row away. */
const AWAY_AT = 0.35
/** Movement before a press becomes a swipe (px). */
const START = 10

/** Whether fingers come as touch events here (then they're what a finger's swipe goes by). */
export const TOUCH_EVENTS = typeof window !== 'undefined' && 'ontouchstart' in window

/**
 * A finger's sideways swipe on `el`, by touch events. Not pointer events: on an iPad a finger's
 * pointer is cancelled as soon as the list it's in could scroll (the queue or the sidebar with
 * enough in it), though the finger goes sideways, and the swipe never started. Touch events keep
 * coming. `move` gets how far it's gone (px, left is negative) once it's sideways, `end` where
 * it was let go; a finger going up or down is left to scroll.
 */
export function onTouchSwipe(
  el: HTMLElement,
  to: { move: (dx: number) => void; end: (dx: number) => void; cancel: () => void },
): () => void {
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
      if (Math.max(Math.abs(dx), Math.abs(dy)) < START) return
      if (Math.abs(dx) < Math.abs(dy)) return void (at = null) // (scrolling)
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

/**
 * Swipe a row right to take it away (the queue's rows): by touch or mouse (press and drag),
 * or sideways on a trackpad. While it moves the row follows (`offset`, px); let go past
 * `AWAY_AT` of its width and `onAway` runs, else it slides back. With `upright`, a mouse
 * dragging it up or down moves it instead. Neither is a click (`swiped()` says so, for the
 * row's click handler).
 */
export function useSwipeAway<T extends HTMLElement>(onAway: () => void, enabled = true, upright: Upright | null = null) {
  const [offset, setOffset] = useState(0)
  const row = useRef<T | null>(null)
  const press = useRef<{ x: number; y: number; id: number; on: false | 'side' | 'up' } | null>(null)
  const justSwiped = useRef(false)
  const away = useRef(onAway)
  useEffect(() => {
    away.current = onAway
  })

  const settle = (dx: number) => {
    const width = row.current?.offsetWidth ?? 1
    if (dx > width * AWAY_AT) {
      setOffset(width)
      away.current()
    } else setOffset(0)
  }

  // A trackpad's sideways swipe: wheel events (not passive, so the browser's back gesture
  // doesn't take it), settled once they stop.
  useEffect(() => {
    const el = row.current
    if (!el || !enabled) return
    let dx = 0
    let timer = 0
    const wheel = (e: WheelEvent) => {
      if (Math.abs(e.deltaX) <= Math.abs(e.deltaY)) return
      e.preventDefault()
      dx = Math.max(0, dx - e.deltaX)
      setOffset(dx)
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        settle(dx)
        dx = 0
      }, 160)
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => {
      el.removeEventListener('wheel', wheel)
      window.clearTimeout(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled])

  // A finger's swipe, by touch events (see `onTouchSwipe`).
  useEffect(() => {
    const el = row.current
    if (!el || !enabled || !TOUCH_EVENTS) return
    return onTouchSwipe(el, {
      move: (dx) => setOffset(Math.max(0, dx)),
      end: (dx) => {
        // (Not a tap, should one follow at once; often none does after a finger's swipe.)
        justSwiped.current = true
        window.setTimeout(() => (justSwiped.current = false), 400)
        settle(Math.max(0, dx))
      },
      cancel: () => setOffset(0),
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled])

  const handlers = enabled
    ? {
        onPointerDown: (e: ReactPointerEvent) => {
          if (e.button !== 0 || (TOUCH_EVENTS && e.pointerType === 'touch')) return
          press.current = { x: e.clientX, y: e.clientY, id: e.pointerId, on: false }
        },
        onPointerMove: (e: ReactPointerEvent) => {
          const p = press.current
          if (!p || p.id !== e.pointerId) return
          const dx = e.clientX - p.x
          const dy = e.clientY - p.y
          if (!p.on) {
            if (Math.max(Math.abs(dx), Math.abs(dy)) < START) return
            if (Math.abs(dx) >= Math.abs(dy)) p.on = 'side'
            else if (upright && e.pointerType !== 'touch') {
              p.on = 'up'
              upright.start()
            } else return void (press.current = null) // (scrolling)
            row.current?.setPointerCapture?.(e.pointerId)
          }
          if (p.on === 'up') upright?.move(row.current ?? e.currentTarget, e.clientY)
          else setOffset(Math.max(0, dx))
        },
        onPointerUp: (e: ReactPointerEvent) => {
          const p = press.current
          press.current = null
          if (!p?.on) return
          justSwiped.current = true
          if (p.on === 'up') upright?.drop()
          else settle(Math.max(0, e.clientX - p.x))
        },
        onPointerCancel: (e: ReactPointerEvent) => {
          if (TOUCH_EVENTS && e.pointerType === 'touch') return // (its swipe goes by touch events)
          if (press.current?.on === 'up') upright?.cancel()
          press.current = null
          setOffset(0)
        },
        // (Not the browser's own drag of its picture or text.)
        onDragStart: (e: DragEvent) => e.preventDefault(),
      }
    : {}

  return {
    ref: row,
    offset,
    handlers,
    /** Whether the click that follows was a swipe (and so not a click). */
    swiped: () => {
      const was = justSwiped.current
      justSwiped.current = false
      return was
    },
  }
}
