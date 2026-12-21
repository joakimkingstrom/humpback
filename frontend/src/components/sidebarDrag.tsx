import { useEffect, useRef, useState, type TouchEvent as ReactTouchEvent } from 'react'
import { createPortal } from 'react-dom'
import { SidebarDragOverlay } from './SidebarDragOverlay'
import type { Upright } from './swipeAway'

/**
 * Dragging things about Play's sidebar: within Pinned, Your radios and Playlists to put them
 * in another order, from one of those into Pinned (or out of it, back to its own section), to
 * the top to pin it when nothing's pinned yet, and to the bottom to take it off.
 *
 * - The mouse: press one and move it up or down (sideways is still a swipe).
 * - A finger: hold one a moment, then move it (moving straight away scrolls).
 * - The keyboard: Alt + ↑ / ↓ on one moves it a place (`step`).
 * - Escape, while dragging, puts it back.
 *
 * Sections hold their rows in an element marked `data-drop-list` (with `data-shut` when
 * folded), and each row is marked `data-drag-row` with its id. The overlay (what's dragged,
 * where it would go, and the two areas) is drawn over the sidebar (`frame`).
 */

export type DragList = 'pinned' | 'radios' | 'playlists'
export type Target = { to: DragList; place: number } | { to: 'pin' | 'remove' }
/** What's dragged: its id, where from, and what the lifted copy shows. */
export type Dragged = { id: string; from: DragList; title: string; pic: string | null; round: boolean }

export type Drag = Dragged & { y: number; grab: number; target: Target | null; line: number | null }

/** How long a finger holds one before it can be dragged (ms), and how far it may wander first. */
const TOUCH_HOLD_MS = 450
const TOUCH_SLOP = 8
/** Near the top or bottom of the sidebar (px), it scrolls; this fast at the edge (px a frame). */
const EDGE = 48
const SCROLL = 12
/** The Pin and Remove areas' height (px). */
export const ZONE_PX = 56

export function useSidebarDrag({
  frame,
  pinZone,
  accepts,
  onDrop,
}: {
  /** The sidebar: what the overlay is drawn over, with its scrolling part (`data-sidebar-scroll`). */
  frame: HTMLElement | null
  /** Whether the "pin here" area shows at the top (nothing pinned shows). */
  pinZone: boolean
  /** Whether what's dragged can go into a section. */
  accepts: (d: Dragged, to: DragList) => boolean
  onDrop: (d: Dragged, target: Target) => void
}) {
  const [drag, setDrag] = useState<Drag | null>(null)
  const now = useRef<Drag | null>(null)
  const props = useRef({ frame, pinZone, accepts, onDrop })
  useEffect(() => {
    props.current = { frame, pinZone, accepts, onDrop }
  })
  const update = (next: Drag | null) => {
    now.current = next
    setDrag(next)
  }

  /** Where it'd go with the pointer at `y`, and the line showing it (from the sidebar's top). */
  const aim = (d: Dragged, y: number): Pick<Drag, 'target' | 'line'> => {
    const box = props.current.frame
    if (!box) return { target: null, line: null }
    const top = box.getBoundingClientRect().top
    for (const zone of box.querySelectorAll<HTMLElement>('[data-drop-zone]')) {
      const r = zone.getBoundingClientRect()
      if (y >= r.top && y <= r.bottom) return { target: { to: zone.dataset.dropZone as 'pin' | 'remove' }, line: null }
    }
    for (const list of box.querySelectorAll<HTMLElement>('[data-drop-list]')) {
      const to = list.dataset.dropList as DragList
      const r = list.getBoundingClientRect()
      if (y < r.top || y > r.bottom || !props.current.accepts(d, to)) continue
      const rows = [...list.querySelectorAll<HTMLElement>('[data-drag-row]')].filter((el) => el.dataset.dragRow !== d.id)
      if (list.dataset.shut !== undefined || !rows.length) return { target: { to, place: Infinity }, line: null }
      const place = rows.findIndex((el) => {
        const b = el.getBoundingClientRect()
        return y < b.top + b.height / 2
      })
      const at = place === -1 ? rows[rows.length - 1].getBoundingClientRect().bottom : rows[place].getBoundingClientRect().top
      return { target: { to, place: place === -1 ? rows.length : place }, line: at - top }
    }
    return { target: null, line: null }
  }

  const begin = (d: Dragged, row: Element, y: number) => {
    update({ ...d, y, grab: y - row.getBoundingClientRect().top, ...aim(d, y) })
  }
  const move = (y: number) => {
    const d = now.current
    if (d) update({ ...d, y, ...aim(d, y) })
  }
  const end = (keep: boolean) => {
    const d = now.current
    update(null)
    if (keep && d?.target) props.current.onDrop(d, d.target)
  }

  // While dragging: Escape puts it back, and near the top or bottom the sidebar scrolls.
  const dragging = drag !== null
  useEffect(() => {
    if (!dragging) return
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      end(false)
    }
    let frameId = 0
    const tick = () => {
      const d = now.current
      const scroller = props.current.frame?.querySelector<HTMLElement>('[data-sidebar-scroll]')
      if (d && scroller) {
        const r = scroller.getBoundingClientRect()
        const by = d.y < r.top + EDGE ? -SCROLL : d.y > r.bottom - EDGE - ZONE_PX ? SCROLL : 0
        if (by && (scroller.scrollTop + by >= 0 || by > 0)) {
          const was = scroller.scrollTop
          scroller.scrollTop += by
          if (scroller.scrollTop !== was) move(d.y)
        }
      }
      frameId = requestAnimationFrame(tick)
    }
    frameId = requestAnimationFrame(tick)
    document.addEventListener('keydown', key, true)
    document.documentElement.dataset.dragging = ''
    return () => {
      cancelAnimationFrame(frameId)
      document.removeEventListener('keydown', key, true)
      delete document.documentElement.dataset.dragging
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dragging])

  /** The mouse's drag up or down, for a row's swipe (`upright`). */
  const grip = (d: Dragged): Upright => ({
    start: () => {},
    // (Lifted at its first move, from where the row is.)
    move: (row, y) => (now.current ? move(y) : begin(d, row, y)),
    drop: () => end(true),
    cancel: () => end(false),
  })

  /** A finger's hold and drag, for a row's own touch events (`onTouchStart`). */
  const touch = (d: Dragged) => (e: ReactTouchEvent) => {
    if (e.touches.length !== 1 || now.current) return
    const row = e.currentTarget
    const from = e.touches[0]
    const id = from.identifier
    const at = { x: from.clientX, y: from.clientY }
    let held = false
    const mine = (ev: TouchEvent) => [...ev.changedTouches].find((t) => t.identifier === id)
    const timer = window.setTimeout(() => {
      held = true
      navigator.vibrate?.(8)
      begin(d, row, at.y)
    }, TOUCH_HOLD_MS)
    const moved = (ev: TouchEvent) => {
      const t = mine(ev)
      if (!t) return
      if (!held) {
        if (Math.hypot(t.clientX - at.x, t.clientY - at.y) > TOUCH_SLOP) stop() // (a scroll or a swipe)
        return
      }
      if (ev.cancelable) ev.preventDefault()
      move(t.clientY)
    }
    const lifted = (ev: TouchEvent) => {
      if (!mine(ev)) return
      const was = held
      stop()
      if (was) {
        ev.preventDefault() // (no click from it)
        end(ev.type === 'touchend')
      }
    }
    function stop() {
      window.clearTimeout(timer)
      document.removeEventListener('touchmove', moved)
      document.removeEventListener('touchend', lifted)
      document.removeEventListener('touchcancel', lifted)
    }
    document.addEventListener('touchmove', moved, { passive: false })
    document.addEventListener('touchend', lifted)
    document.addEventListener('touchcancel', lifted)
  }

  const overlay =
    drag && frame ? createPortal(<SidebarDragOverlay drag={drag} frame={frame} pinZone={pinZone && drag.from !== 'pinned'} />, frame) : null

  return { dragging: drag?.id ?? null, grip, touch, overlay, active: () => now.current !== null }
}
