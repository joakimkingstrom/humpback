import { useRef, type MouseEvent, type PointerEvent } from 'react'

/** How long a press is a long one (ms). */
export const HOLD_MS = 450

/** A click, or (held down) a long press: Next's skip or fade. Without `onHold`, just the click. */
export function useLongPress(onClick: (e?: MouseEvent) => void, onHold?: () => void) {
  const timer = useRef(0)
  const held = useRef(false)
  const stop = () => window.clearTimeout(timer.current)
  if (!onHold) return { onClick }
  return {
    onPointerDown: (e: PointerEvent) => {
      if (e.button !== 0) return
      held.current = false
      stop()
      timer.current = window.setTimeout(() => {
        held.current = true
        onHold()
      }, HOLD_MS)
    },
    onPointerUp: stop,
    onPointerLeave: stop,
    onPointerCancel: stop,
    // (The click that ends a long press isn't a click as well.)
    onClick: (e: MouseEvent) => {
      if (held.current) {
        held.current = false
        return
      }
      onClick(e)
    },
  }
}

/** What Next's tooltip says, when a long press does something else than a click. */
export function nextTip(settings: { skip_fade: boolean; hold_fade: boolean }): string {
  if (settings.skip_fade === settings.hold_fade) return 'Next'
  return settings.hold_fade ? 'Next (hold it to fade into the next track)' : 'Next (hold it to skip at once)'
}
