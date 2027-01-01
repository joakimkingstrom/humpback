import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { focusOpener } from '../focus'
import { buttonClass, iconButton } from './looks'

/** One thing in a menu: something to do, or a page to go to. (No tooltips: one would cover
 * the item above it. What each does is said where it leads.) */
export type MenuItem = { label: string } & ({ onSelect: () => void } | { to: string })

const item = 'block w-full rounded-lg px-3 py-2 text-left text-sm font-medium text-muted hover:bg-surface-2 hover:text-text'

/**
 * A button that opens a short list of things to do (a page's Tools): the same box as the
 * header's menus. A click away, Esc or picking one closes it.
 */
export function MenuButton({
  label,
  items,
  align = 'right',
  icon,
  on = false,
}: {
  label: ReactNode
  items: MenuItem[]
  align?: 'left' | 'right'
  /** A small icon button instead, which `label` (words) names. `on`: what it does is done. */
  icon?: ReactNode
  on?: boolean
}) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const id = useId()
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      focusOpener(box.current)
      setOpen(false)
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', esc)
    }
  }, [open])
  // Opened by a key, its first item is focused; the arrow keys move between them.
  const list = useRef<HTMLDivElement>(null)
  const stepTo = (at: number) => {
    const all = list.current?.querySelectorAll<HTMLElement>('[role=menuitem]') ?? []
    all[(at + all.length) % all.length]?.focus()
  }
  const byKey = useRef(false)
  useEffect(() => {
    if (open && byKey.current) stepTo(0)
  }, [open])
  // (Before what it does: a dialog it opens goes back to this button as it closes.)
  const close = () => {
    focusOpener(box.current)
    setOpen(false)
  }
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-label={icon && typeof label === 'string' ? label : undefined}
        onClick={(e) => {
          byKey.current = e.detail === 0
          setOpen(!open)
        }}
        className={icon ? `${iconButton} ${on ? 'bg-surface-2 text-danger' : ''}` : `${buttonClass('secondary', 'sm')} gap-1.5`}
      >
        {icon ?? label}
        {!icon && (
          <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth={2.5} aria-hidden>
            <path d="m6 9 6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )}
      </button>
      {open && (
        <div
          ref={list}
          id={id}
          role="menu"
          onKeyDown={(e) => {
            const all = [...(list.current?.querySelectorAll('[role=menuitem]') ?? [])]
            const at = all.indexOf(e.target as Element)
            const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[e.key]
            if (to === undefined) return
            e.preventDefault()
            stepTo(to)
          }}
          className={`absolute top-full z-40 mt-1.5 flex min-w-56 flex-col gap-1 rounded-xl border border-border glass bg-surface p-1 shadow-2xl ${align === 'right' ? 'right-0' : 'left-0'}`}
        >
          {items.map((x) =>
            'to' in x ? (
              <Link key={x.label} to={x.to} role="menuitem" className={item} onClick={close}>
                {x.label}
              </Link>
            ) : (
              <button
                key={x.label}
                type="button"
                role="menuitem"
                className={item}
                onClick={() => {
                  close()
                  x.onSelect()
                }}
              >
                {x.label}
              </button>
            ),
          )}
        </div>
      )}
    </div>
  )
}
