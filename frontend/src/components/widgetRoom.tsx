import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'

/** The room a widget has in its card (px; 0 before it's measured), and its card's share of the
 * page's width as it's shown (0 to 1): it shows as much as fits. */
export type Room = { width: number; height: number; share: number }
export const RoomOf = createContext<Room>({ width: 0, height: 0, share: 0 })
export const useRoom = () => useContext(RoomOf)

/** Wider than a third of the page (and not squeezed): room for a widget's list to go sideways,
 * in columns. */
export function useWide(): boolean {
  const { width, share } = useRoom()
  return share > 0.4 && width >= 440
}

/** Sideways scrolling for a list: where it is (for the arrows at its ends), and the arrows,
 * each a page on (`top`: how far down they sit, px or a share of the list's height). */
export function useSideways(gap: number, top: number | `${number}%`) {
  const list = useRef<HTMLOListElement & HTMLUListElement>(null)
  const [ends, setEnds] = useState({ left: false, right: false })
  const look = () => {
    const el = list.current
    if (!el) return
    const left = el.scrollLeft > 2
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 2
    setEnds((e) => (e.left === left && e.right === right ? e : { left, right }))
  }
  // At its start until it's scrolled: a browser re-snapping it as it's laid out (Safari, as
  // the widgets are measured and their pictures come in) left it at its far end.
  const moved = useRef(false)
  const toStart = () => {
    const el = list.current
    if (el && !moved.current && el.scrollLeft !== 0) el.scrollLeft = 0
  }
  useLayoutEffect(() => {
    toStart()
    look()
  })
  useEffect(() => {
    const el = list.current
    if (!el) return
    const mine = () => (moved.current = true)
    // (A picture coming in or a new size: still at its start, and the arrows where there's more.)
    const kept = () => {
      toStart()
      look()
    }
    el.addEventListener('wheel', mine, { passive: true })
    el.addEventListener('pointerdown', mine)
    el.addEventListener('touchstart', mine, { passive: true })
    el.addEventListener('keydown', mine)
    el.addEventListener('load', kept, true) // (a picture in it)
    const watch = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(kept)
    watch?.observe(el)
    return () => {
      el.removeEventListener('wheel', mine)
      el.removeEventListener('pointerdown', mine)
      el.removeEventListener('touchstart', mine)
      el.removeEventListener('keydown', mine)
      el.removeEventListener('load', kept, true)
      watch?.disconnect()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const go = (by: -1 | 1) => {
    moved.current = true
    const el = list.current
    el?.scrollBy({
      left: by * (el.clientWidth + gap),
      behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
    })
  }
  // (Inside the strip's edges: a widget that fills its height clips what's outside them. The
  // right one leaves room for its shadow.)
  const arrow = (side: 'left' | 'right') => (
    <button
      type="button"
      aria-label={side === 'left' ? 'Back' : 'More'}
      onClick={() => go(side === 'left' ? -1 : 1)}
      className={`absolute z-[1] flex size-9 -translate-y-1/2 items-center justify-center rounded-full border border-border bg-surface/95 text-text opacity-0 shadow-lg backdrop-blur transition-opacity group-hover/strip:opacity-100 focus-visible:opacity-100 ${side === 'left' ? 'left-1' : 'right-2'}`}
      style={{ top }}
    >
      <svg
        viewBox="0 0 24 24"
        className="size-4"
        fill="none"
        stroke="currentColor"
        strokeWidth={2.4}
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
      >
        <path d={side === 'left' ? 'm15 18-6-6 6-6' : 'm9 6 6 6-6 6'} />
      </svg>
    </button>
  )
  return { list, ends, look, arrow }
}
