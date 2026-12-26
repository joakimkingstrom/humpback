import { useEffect, useLayoutEffect, useRef, useState } from 'react'

type Place = { x: number; y: number; w: number; h: number }

/**
 * What marks the one you're on in a row or list (a toggle's choice, a tab, a menu's page): one
 * marker that slides to the next one chosen, instead of each drawing its own. `box`: the row
 * (positioned; it may scroll), `look`: the classes the chosen one would have had (its pill, its
 * underline, its background), so the marker looks just as it did, in every style. The chosen one
 * is the one marked `data-on` or `marked-on` (else the one pressed, or the link to the page
 * you're on).
 * Measured, so it fits any width, and again as the row changes size (a style's frame, a
 * narrower window, a list growing). `key`: what changes when another is chosen.
 */
export function useSlidingMarker<E extends HTMLElement>(key: unknown, look: string, on = true) {
  const box = useRef<E>(null)
  const [at, setAt] = useState<Place | null>(null)
  // (Not gliding in from nowhere the first time: in place, then sliding from there on.)
  const [ready, setReady] = useState(false)
  useLayoutEffect(() => {
    const row = box.current
    if (!on || !row) return
    const measure = () => {
      const chosen =
        row.querySelector<HTMLElement>('[data-on], .marked-on') ??
        row.querySelector<HTMLElement>("button[aria-pressed='true'], a[aria-current='page']")
      if (!chosen) return setAt(null)
      const outer = row.getBoundingClientRect()
      const inner = chosen.getBoundingClientRect()
      // (Inside the row's border, and where it is in a row that scrolls: the marker scrolls with it.)
      const next = {
        x: inner.left - outer.left - row.clientLeft + row.scrollLeft,
        y: inner.top - outer.top - row.clientTop + row.scrollTop,
        w: inner.width,
        h: inner.height,
      }
      setAt((was) => (was && was.x === next.x && was.y === next.y && was.w === next.w && was.h === next.h ? was : next))
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(measure)
    watch.observe(row)
    row.querySelectorAll(':scope > *, [data-on]').forEach((b) => watch.observe(b))
    return () => watch.disconnect()
  }, [on, key])
  useEffect(() => {
    if (!at || ready) return
    const frame = requestAnimationFrame(() => setReady(true))
    return () => cancelAnimationFrame(frame)
  }, [at, ready])
  const node =
    on && at ? (
      <span
        aria-hidden
        className={`slide-marker pointer-events-none absolute left-0 top-0 ${look} ${ready ? 'seg-pill-moves' : ''}`}
        style={{ transform: `translate(${at.x}px, ${at.y}px)`, width: at.w, height: at.h }}
      />
    ) : null
  return { box, node }
}

/** The accent pill under the chosen button of a row of toggles (Segmented, the header's Explore
 * and Play), sliding to the next one chosen. */
export function useSlidingPill<E extends HTMLElement>(on: boolean, value: unknown) {
  return useSlidingMarker<E>(value, 'seg-pill rounded-md bg-accent shadow-sm', on)
}
