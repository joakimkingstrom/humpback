import { focusOpener } from '../focus'
import { Tooltip } from './Tooltip'
import { useEffect, useId, useRef, useState } from 'react'
import { iconButton } from './looks'
import { useTheme } from '../theme'
import { POPOVER_PANEL, POPOVER_ROOT } from './headerPopover'
import { ThemeOptions } from './ThemeOptions'

/** The light/dark button, as a menu: the theme and the album covers behind the pages
 * (ThemeOptions, as on the profile). */
export function ThemeMenu() {
  const [theme] = useTheme()
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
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
    <div ref={root} className={POPOVER_ROOT}>
      <Tooltip content={open ? null : 'Theme and background'}>
        <button
          type="button"
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={id}
          aria-label="Theme and background"
          onClick={() => setOpen((o) => !o)}
          className={iconButton}
        >
          {/* The same size and stroke as the bell and the sign-out icon beside it. */}
          <svg
            viewBox="0 0 24 24"
            className="size-5"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            {theme === 'dark' ? (
              <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />
            ) : (
              <>
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
              </>
            )}
          </svg>
        </button>
      </Tooltip>
      {open && (
        <div
          id={id}
          role="dialog"
          aria-label="Theme and background"
          className={`${POPOVER_PANEL} w-72 space-y-4 rounded-2xl border border-border glass bg-surface p-4 text-sm shadow-lg`}
        >
          <ThemeOptions />
        </div>
      )}
    </div>
  )
}
