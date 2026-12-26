import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from 'react'
import { moved } from './reorder'

/** Pixels a pointer moves before a press counts as a drag (or, on a touch screen, a scroll). */
const SLOP = 6
/** How long a finger holds something before it can be dragged (moving sooner scrolls). */
const TOUCH_HOLD_MS = 450
const EASE = 'cubic-bezier(0.3, 0.7, 0.2, 1)'

type Press<K> = {
  id: number
  key: K
  /** Where the pointer took hold of it, from its corner. */
  dx: number
  dy: number
  x: number
  y: number
  touch: boolean
  timer: number | null
  mode: 'press' | 'drag'
}

const reduced = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)

/**
 * Things in a list or a grid put in another order by dragging them:
 * - with a mouse, press one and move it: it follows the pointer, and the others make room
 *   where it would go (a plain click still does what it did);
 * - on a touch screen, hold one a moment first (moving at once scrolls the page);
 * - from the keyboard, Alt + ← / → on one moves it a place;
 * - Escape, while dragging, puts it back.
 * Each item is marked by `item(key)`; the list gets `list`. `onReorder` gets the new order when
 * one is let go somewhere new.
 */
export function useDragOrder<K extends string | number>(order: K[], onReorder: (order: K[]) => void) {
  const box = useRef<HTMLElement | null>(null)
  const [preview, setPreview] = useState<K[] | null>(null)
  const [dragging, setDragging] = useState<K | null>(null)
  const press = useRef<Press<K> | null>(null)
  const swallowClick = useRef(false)
  const refocus = useRef<HTMLElement | null>(null)
  const shown = preview ?? order
  // (Where each was last laid out, to glide the others from there to their new places.)
  const laidOut = useRef(new Map<string, { x: number; y: number }>())

  const element = (key: K) => box.current?.querySelector<HTMLElement>(`[data-drag-key="${CSS.escape(String(key))}"]`) ?? null

  /** The one being dragged, under the pointer (it keeps its place in the layout: moved there). */
  const place = useCallback(() => {
    const p = press.current
    const list = box.current
    if (!p || p.mode !== 'drag' || !list) return
    const el = element(p.key)
    if (!el) return
    const at = list.getBoundingClientRect()
    el.style.transform = `translate(${p.x - at.left - p.dx - el.offsetLeft}px, ${p.y - at.top - p.dy - el.offsetTop}px) scale(1.04)`
  }, [])

  useLayoutEffect(() => {
    const list = box.current
    if (!list) return
    const motion = !reduced()
    for (const el of list.querySelectorAll<HTMLElement>('[data-drag-key]')) {
      const key = el.dataset.dragKey!
      const now = { x: el.offsetLeft, y: el.offsetTop }
      const was = laidOut.current.get(key)
      laidOut.current.set(key, now)
      if (!motion || !was || String(dragging) === key || (was.x === now.x && was.y === now.y)) continue
      el.animate?.([{ transform: `translate(${was.x - now.x}px, ${was.y - now.y}px)` }, { transform: 'none' }], {
        duration: 220,
        easing: EASE,
      })
    }
    place()
    // (Moved from the keyboard: React may have taken the focused one out and put it back.)
    if (refocus.current && document.activeElement !== refocus.current && refocus.current.isConnected) refocus.current.focus()
    refocus.current = null
  }, [shown, dragging, place])

  // While dragging on a touch screen, the page mustn't scroll instead.
  useEffect(() => {
    if (dragging === null) return
    const stop = (e: TouchEvent) => e.preventDefault()
    document.addEventListener('touchmove', stop, { passive: false })
    document.documentElement.dataset.dragging = ''
    return () => {
      document.removeEventListener('touchmove', stop)
      delete document.documentElement.dataset.dragging
    }
  }, [dragging])

  const start = () => {
    const p = press.current
    if (!p) return
    p.mode = 'drag'
    try {
      box.current?.setPointerCapture(p.id)
    } catch {
      // (Already let go.)
    }
    setDragging(p.key)
    setPreview(order)
  }

  const end = (keep: boolean) => {
    const p = press.current
    press.current = null
    if (p?.timer) window.clearTimeout(p.timer)
    if (p?.mode !== 'drag') return
    const el = element(p.key)
    if (el) {
      // It settles into its place from where it was let go.
      const from = el.style.transform
      el.style.transform = ''
      if (from && !reduced()) el.animate?.([{ transform: from }, { transform: 'none' }], { duration: 180, easing: EASE })
    }
    if (keep && preview && preview.join() !== order.join()) onReorder(preview)
    setDragging(null)
    setPreview(null)
    // A click that comes with letting go isn't one (but only that one).
    swallowClick.current = true
    window.setTimeout(() => (swallowClick.current = false), 0)
  }

  const list = {
    ref: (el: HTMLElement | null) => {
      box.current = el
    },
    onPointerDown: (e: PointerEvent) => {
      if (e.button !== 0 || press.current) return
      const item = (e.target as HTMLElement).closest<HTMLElement>('[data-drag-key]')
      if (!item || !box.current?.contains(item)) return
      const key = shown.find((k) => String(k) === item.dataset.dragKey)
      if (key === undefined) return
      const r = item.getBoundingClientRect()
      const touch = e.pointerType === 'touch'
      press.current = {
        id: e.pointerId,
        key,
        dx: e.clientX - r.left,
        dy: e.clientY - r.top,
        x: e.clientX,
        y: e.clientY,
        touch,
        timer: null,
        mode: 'press',
      }
      if (touch) press.current.timer = window.setTimeout(start, TOUCH_HOLD_MS)
    },
    onPointerMove: (e: PointerEvent) => {
      const p = press.current
      if (!p || p.id !== e.pointerId) return
      const far = Math.hypot(e.clientX - p.x, e.clientY - p.y) > SLOP
      if (p.mode === 'press') {
        if (!far) return
        if (p.touch) return end(false) // (a scroll)
        start()
      }
      e.preventDefault()
      p.x = e.clientX
      p.y = e.clientY
      // Where it would go: the place whose middle is nearest the pointer.
      const listEl = box.current!
      const at = listEl.getBoundingClientRect()
      const x = p.x - at.left
      const y = p.y - at.top
      let best: string | null = null
      let nearest = Infinity
      for (const el of listEl.querySelectorAll<HTMLElement>('[data-drag-key]')) {
        const d = Math.hypot(el.offsetLeft + el.offsetWidth / 2 - x, el.offsetTop + el.offsetHeight / 2 - y)
        if (d < nearest) [nearest, best] = [d, el.dataset.dragKey!]
      }
      const over = shown.findIndex((k) => String(k) === best)
      const next = over === -1 ? shown : moved(shown, p.key, over)
      if (next !== shown) setPreview(next)
      else place()
    },
    onPointerUp: (e: PointerEvent) => press.current?.id === e.pointerId && end(true),
    onPointerCancel: (e: PointerEvent) => press.current?.id === e.pointerId && end(false),
    onClickCapture: (e: MouseEvent) => {
      if (!swallowClick.current) return
      e.preventDefault()
      e.stopPropagation()
      swallowClick.current = false
    },
    onKeyDown: (e: KeyboardEvent) => {
      if (press.current?.mode === 'drag' && e.key === 'Escape') {
        e.preventDefault()
        return end(false)
      }
      if (!e.altKey || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return
      const item = (e.target as HTMLElement).closest<HTMLElement>('[data-drag-key]')
      const key = order.find((k) => String(k) === item?.dataset.dragKey)
      if (key === undefined) return
      e.preventDefault()
      const to = order.indexOf(key) + (e.key === 'ArrowLeft' ? -1 : 1)
      if (to < 0 || to >= order.length) return
      refocus.current = e.target as HTMLElement
      onReorder(moved(order, key, to))
    },
  }

  /** What an item needs: its key, and (the one being dragged) above the others. */
  const item = (key: K) => ({
    'data-drag-key': String(key),
    'data-dragged': dragging === key || undefined,
  })

  return { shown, dragging, list, item }
}
