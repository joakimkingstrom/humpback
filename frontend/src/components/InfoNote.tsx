import { focusOpener } from '../focus'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'

/** A small (i) button, for a note too long for a tooltip: a click (or a tap) opens it under
 * the button, a click elsewhere or Escape closes it. Put it in a card's `action`. */
export function InfoNote({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLSpanElement>(null)
  const id = useId()
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      focusOpener(root.current)
      setOpen(false)
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', escape)
    }
  }, [open])
  return (
    <span ref={root} className="relative inline-flex">
      <button
        type="button"
        aria-label={label}
        aria-expanded={open}
        aria-controls={id}
        title={label}
        onClick={() => setOpen((o) => !o)}
        className="rounded-full p-0.5 text-muted hover:text-text"
      >
        <svg
          viewBox="0 0 24 24"
          className="size-[1.1rem]"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 11v5.5M12 7.8v.1" />
        </svg>
      </button>
      {open && (
        <div
          id={id}
          role="note"
          className="absolute right-0 top-full z-20 mt-2 w-72 max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-surface p-3 text-left text-xs font-normal normal-case leading-relaxed tracking-normal text-text shadow-lg"
        >
          {children}
        </div>
      )}
    </span>
  )
}
