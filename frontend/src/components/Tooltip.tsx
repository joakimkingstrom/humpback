import { cloneElement, isValidElement, useEffect, useId, useLayoutEffect, useRef, useState, type ReactElement, type ReactNode } from 'react'
import { createPortal } from 'react-dom'

const DELAY = 250
const GAP = 6
const EDGE = 8

/**
 * A site-styled tooltip for whatever it wraps: shown on hover (after a short delay) and
 * on keyboard focus, placed above (or below, near the top of the screen) and kept on
 * screen. The text is linked with aria-describedby, so screen readers announce it too.
 */
export function Tooltip({ content, children, className = '' }: { content: ReactNode; children: ReactNode; className?: string }) {
  const id = useId()
  const anchor = useRef<HTMLSpanElement>(null)
  const bubble = useRef<HTMLDivElement>(null)
  const timer = useRef<number | undefined>(undefined)
  const [open, setOpen] = useState(false)

  const show = (delay: number) => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setOpen(true), delay)
  }
  const hide = () => {
    window.clearTimeout(timer.current)
    setOpen(false)
  }

  // Place the bubble once it's rendered and its size is known (no extra render).
  useLayoutEffect(() => {
    const target = anchor.current?.getBoundingClientRect()
    const el = bubble.current
    if (!open || !target || !el) return
    const { width, height } = el.getBoundingClientRect()
    const left = Math.min(Math.max(EDGE, target.left + target.width / 2 - width / 2), window.innerWidth - width - EDGE)
    const above = target.top - height - GAP
    el.style.left = `${left}px`
    el.style.top = `${above >= EDGE ? above : target.bottom + GAP}px`
    el.style.visibility = 'visible'
  }, [open])

  return (
    <span
      ref={anchor}
      className={`inline-flex ${className}`}
      onMouseEnter={() => show(DELAY)}
      onMouseLeave={hide}
      onFocus={() => show(0)}
      onBlur={hide}
      onKeyDown={(e) => e.key === 'Escape' && hide()}
    >
      {isValidElement(children)
        ? cloneElement(children as ReactElement<{ 'aria-describedby'?: string }>, {
            'aria-describedby': open ? id : undefined,
          })
        : children}
      {open &&
        content != null &&
        content !== false &&
        content !== '' &&
        createPortal(
          <div
            ref={bubble}
            id={id}
            role="tooltip"
            style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
            className="pointer-events-none z-50 max-w-xs whitespace-pre-line rounded-md border border-border glass bg-surface-2 px-2.5 py-1.5 text-xs text-text shadow-lg"
          >
            {content}
          </div>,
          // (In full screen only what's inside it is drawn: karaoke's buttons' tips go there.)
          document.fullscreenElement ?? document.body,
        )}
    </span>
  )
}

/**
 * The same tooltip for every plain `title` in the app (a cell, a truncated path, a link), so
 * the browser's own never shows. On hover or focus, the element's title moves to
 * `data-tip` (keeping it for screen readers as its name or description) and the bubble
 * shows it. Mounted once, at the root.
 */
export function TitleTips() {
  const [tip, setTip] = useState<{ text: string; el: Element } | null>(null)
  const bubble = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let timer: number | undefined
    let current: Element | null = null
    const hide = () => {
      window.clearTimeout(timer)
      current = null
      setTip(null)
    }
    const take = (target: EventTarget | null): { el: Element; text: string } | null => {
      const el = target instanceof Element ? target.closest('[title], [data-tip]') : null
      if (!el) return null
      const title = el.getAttribute('title')
      if (title !== null) {
        // (Moved, so the browser has nothing to show; a screen reader still gets it.)
        el.removeAttribute('title')
        if (title) {
          el.setAttribute('data-tip', title)
          const named = el.hasAttribute('aria-label') || el.hasAttribute('aria-labelledby')
          if (!named && !el.textContent?.trim()) el.setAttribute('aria-label', title)
          else if (!named || el.getAttribute('aria-label') !== title) el.setAttribute('aria-description', title)
        }
      }
      const text = el.getAttribute('data-tip')
      return text ? { el, text } : null
    }
    const show = (target: EventTarget | null, delay: number) => {
      const found = take(target)
      if (!found) return
      if (found.el === current) return
      window.clearTimeout(timer)
      current = found.el
      setTip(null)
      timer = window.setTimeout(() => setTip(found), delay)
    }
    const over = (e: PointerEvent) => show(e.target, DELAY)
    const out = (e: PointerEvent) => {
      if (current && !(e.relatedTarget instanceof Node && current.contains(e.relatedTarget))) hide()
    }
    const focus = (e: FocusEvent) => show(e.target, 0)
    const key = (e: KeyboardEvent) => e.key === 'Escape' && hide()
    document.addEventListener('pointerover', over)
    document.addEventListener('pointerout', out)
    document.addEventListener('focusin', focus)
    document.addEventListener('focusout', hide)
    document.addEventListener('pointerdown', hide)
    document.addEventListener('keydown', key)
    window.addEventListener('scroll', hide, true)
    return () => {
      window.clearTimeout(timer)
      document.removeEventListener('pointerover', over)
      document.removeEventListener('pointerout', out)
      document.removeEventListener('focusin', focus)
      document.removeEventListener('focusout', hide)
      document.removeEventListener('pointerdown', hide)
      document.removeEventListener('keydown', key)
      window.removeEventListener('scroll', hide, true)
    }
  }, [])

  useLayoutEffect(() => {
    const el = bubble.current
    if (!tip || !el) return
    const target = tip.el.getBoundingClientRect()
    const { width, height } = el.getBoundingClientRect()
    const left = Math.min(Math.max(EDGE, target.left + target.width / 2 - width / 2), window.innerWidth - width - EDGE)
    const above = target.top - height - GAP
    el.style.left = `${left}px`
    el.style.top = `${above >= EDGE ? above : target.bottom + GAP}px`
    el.style.visibility = 'visible'
  }, [tip])

  return tip
    ? createPortal(
        <div
          ref={bubble}
          role="tooltip"
          style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
          className="pointer-events-none z-50 max-w-xs whitespace-pre-line break-words rounded-md border border-border glass bg-surface-2 px-2.5 py-1.5 text-xs text-text shadow-lg"
        >
          {tip.text}
        </div>,
        document.fullscreenElement ?? document.body,
      )
    : null
}

/** Text cut off with "…" when there's no room: then the whole of it in a tooltip. */
export function CutText({ text, className = '' }: { text: string; className?: string }) {
  const [cut, setCut] = useState(false)
  return (
    <Tooltip content={cut ? text : null} className={`min-w-0 ${className}`}>
      <span
        className="min-w-0 truncate"
        onMouseEnter={(e) => setCut(e.currentTarget.scrollWidth > e.currentTarget.clientWidth)}
        onFocus={(e) => setCut(e.currentTarget.scrollWidth > e.currentTarget.clientWidth)}
      >
        {text}
      </span>
    </Tooltip>
  )
}
