import { useEffect, useLayoutEffect, useRef, useState } from 'react'

/** The accent pill under the chosen button of a row of them (`box`: the row), sliding to the
 * next one chosen. Measured, so it fits buttons of any width, and again as the row changes
 * size (a style's frame, a narrower window). */
export function useSlidingPill<E extends HTMLElement>(on: boolean, value: unknown) {
  const box = useRef<E>(null)
  const [at, setAt] = useState<{ x: number; y: number; w: number; h: number } | null>(null)
  // (Not gliding in from nowhere the first time: in place, then sliding from there on.)
  const [ready, setReady] = useState(false)
  useLayoutEffect(() => {
    const row = box.current
    if (!on || !row) return
    const measure = () => {
      const chosen = row.querySelector<HTMLElement>("button[aria-pressed='true']")
      if (!chosen) return setAt(null)
      const outer = row.getBoundingClientRect()
      const inner = chosen.getBoundingClientRect()
      // (Inside the row's border: the pill is placed from its padding box.)
      setAt({ x: inner.left - outer.left - row.clientLeft, y: inner.top - outer.top - row.clientTop, w: inner.width, h: inner.height })
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(measure)
    watch.observe(row)
    row.querySelectorAll('button').forEach((b) => watch.observe(b))
    return () => watch.disconnect()
  }, [on, value])
  useEffect(() => {
    if (!at || ready) return
    const frame = requestAnimationFrame(() => setReady(true))
    return () => cancelAnimationFrame(frame)
  }, [at, ready])
  const node =
    on && at ? (
      <span
        aria-hidden
        className={`seg-pill pointer-events-none absolute left-0 top-0 rounded-md bg-accent shadow-sm ${ready ? 'seg-pill-moves' : ''}`}
        style={{ transform: `translate(${at.x}px, ${at.y}px)`, width: at.w, height: at.h }}
      />
    ) : null
  return { box, node }
}
