import { focusAnchor, usePopoverFocus } from '../focus'
import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react'

/** A popover's box: beside its button (above it on the bar), on screen and no taller than the
 * room there (it scrolls past that); closed by a click away or Escape. Placed again whenever
 * its size changes: the first time it opens, the dials and the station come in after it's
 * shown, and it would grow off the screen. */
export function usePopover(anchor: RefObject<HTMLButtonElement | null>, onClose: () => void) {
  const box = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const place = () => {
      const at = anchor.current?.getBoundingClientRect()
      if (!at) return
      const above = at.top > window.innerHeight / 2
      el.style.maxHeight = `${Math.max(120, above ? at.top - 18 : window.innerHeight - at.bottom - 18)}px`
      const { width, height } = el.getBoundingClientRect()
      el.style.left = `${Math.max(8, Math.min(at.left + at.width / 2 - width / 2, window.innerWidth - width - 8))}px`
      el.style.top = `${above ? at.top - height - 10 : at.bottom + 10}px`
      el.style.visibility = 'visible'
    }
    place()
    const watch = typeof ResizeObserver === 'function' ? new ResizeObserver(place) : null
    watch?.observe(el)
    window.addEventListener('resize', place)
    return () => {
      watch?.disconnect()
      window.removeEventListener('resize', place)
    }
  }, [box, anchor])
  usePopoverFocus(box, () => anchor.current)
  useEffect(() => {
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && !anchor.current?.contains(e.target as Node) && onClose()
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      focusAnchor(box.current, anchor.current)
      onClose()
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key, true)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', key, true)
    }
  }, [box, anchor, onClose])
  return box
}
