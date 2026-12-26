import { useEffect } from 'react'

/** What's open over the page now and keeps it still: however they close, together or in any
 * order, the page scrolls again once the last one's gone. */
let open = 0
let before = ''

/** Keeps the page behind from scrolling, while `on`. */
export function useScrollLock(on = true) {
  useEffect(() => {
    if (!on) return
    if (open++ === 0) {
      before = document.body.style.overflow
      document.body.style.overflow = 'hidden'
    }
    return () => {
      if (--open === 0) document.body.style.overflow = before
    }
  }, [on])
}
