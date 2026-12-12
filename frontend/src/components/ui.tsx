import { useState, type ButtonHTMLAttributes, type MouseEvent, type ReactNode } from 'react'
import { Loader } from './Mark'
import { buttonClass, cardGrid, type ButtonSize, type Variant } from './looks'
import { Tooltip } from './Tooltip'

/** A pill that's on or off: one of a row of filters or periods. */
export function Chip({
  on,
  size = 'sm',
  className = '',
  children,
  ...props
}: Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'aria-pressed'> & { on: boolean; size?: 'sm' | 'md' }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      className={`pop-outline rounded-full px-3 font-medium ${size === 'md' ? 'py-1.5 text-sm' : 'py-1 text-xs'} ${
        on ? 'bg-accent text-on-accent' : 'bg-surface-2 text-muted hover:text-text'
      } ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}

export function Button({
  variant = 'secondary',
  size = 'md',
  busy = false,
  round = false,
  className = '',
  children,
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant
  size?: ButtonSize
  busy?: boolean
  /** A pill rather than a box (where the buttons beside it are round). */
  round?: boolean
}) {
  return (
    <button
      type="button"
      className={`${buttonClass(variant, size, round)} disabled:cursor-not-allowed disabled:opacity-50 ${className}`}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...props}
    >
      {busy && <Spinner small />}
      {children}
    </button>
  )
}

/** Whether a card is open, remembered in this browser under `key` (closed at first). */
function useCardOpen(key: string | undefined): [boolean, () => void] {
  const storageKey = `card-open:${key}`
  const [open, setOpen] = useState(() => {
    if (!key) return true
    try {
      return localStorage.getItem(storageKey) === '1'
    } catch {
      return false
    }
  })
  const toggle = () =>
    setOpen((was) => {
      try {
        localStorage.setItem(storageKey, was ? '0' : '1')
      } catch {
        // private browsing: just for now
      }
      return !was
    })
  return [open, toggle]
}

/**
 * Something with an explanation: the explanation shows in a tooltip on hovering it (or on
 * reaching it by keyboard or a tap), and a dotted line under it says there is one. For help
 * texts, which never take room on the page or cover what's clickable.
 */
export function Help({ text, children, className = '' }: { text: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Tooltip content={text}>
      <span
        tabIndex={0}
        className={`cursor-help rounded-sm underline decoration-muted/60 decoration-dotted underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${className}`}
      >
        {children}
      </span>
    </Tooltip>
  )
}

export function Card({
  title,
  help,
  action,
  children,
  className = '',
  collapsible,
  summary,
  plain = false,
}: {
  /** A part of another card: its title and contents with no frame of their own. */
  plain?: boolean
  title?: ReactNode
  /** What the card is for: a tooltip on its title. */
  help?: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
  /** Closed until opened (its title becomes the button), each card remembered in this
   * browser under this name. */
  collapsible?: string
  /** Shown in the header instead of `action` while the card is closed. */
  summary?: ReactNode
}) {
  const [open, toggle] = useCardOpen(collapsible)
  // A closed card opens on a click anywhere on it, and an open one closes on a click anywhere
  // on its header (the title stays the button, for the keyboard). Links, buttons and fields
  // in it keep their own clicks.
  const clicked = (e: MouseEvent) => {
    const target = e.target as HTMLElement
    if (target.closest("a, button, input, select, textarea, label, summary, [role='button']")) return
    toggle()
  }
  const closedCard = Boolean(collapsible) && !open
  return (
    <section
      onClick={closedCard ? clicked : undefined}
      className={`${plain ? '' : 'pop-card rounded-2xl border border-border bg-surface p-4 sm:p-5'} ${closedCard ? 'group cursor-pointer' : ''} ${className}`}
    >
      {(title || action || summary) && (
        <header
          onClick={collapsible && open ? clicked : undefined}
          className={`flex items-center justify-between gap-3 ${open ? (plain ? 'mb-2' : 'mb-4') : ''} ${collapsible && open ? 'group cursor-pointer' : ''}`}
        >
          {title && (
            <h2 className={plain ? 'text-sm font-semibold' : 'text-base font-semibold'}>
              {collapsible ? (
                <button
                  type="button"
                  aria-expanded={open}
                  onClick={toggle}
                  title={typeof help === 'string' ? help : undefined}
                  className="flex items-center gap-2 text-left group-hover:text-accent hover:text-accent"
                >
                  <svg
                    viewBox="0 0 16 16"
                    className={`size-3.5 shrink-0 text-muted transition-transform ${open ? 'rotate-90' : ''}`}
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden
                  >
                    <path d="M6 4l4 4-4 4" />
                  </svg>
                  {title}
                </button>
              ) : help ? (
                <Help text={help}>{title}</Help>
              ) : (
                title
              )}
            </h2>
          )}
          {open ? action : summary}
        </header>
      )}
      {open && children}
    </section>
  )
}

/** Loading: the brand's flipper, swimming. */
export function Spinner({ small = false, large = false }: { small?: boolean; large?: boolean }) {
  const size = large ? 'size-14' : small ? 'size-4' : 'size-7'
  return (
    <span role="status" aria-label="Loading" className={`inline-flex shrink-0 ${size}`}>
      {/* (Small, it's drawn half as large again: the picture has room round it for the swim.) */}
      <Loader className={small ? 'size-full scale-150' : 'size-full'} />
    </span>
  )
}

export function Notice({ tone = 'info', children }: { tone?: 'info' | 'error' | 'warn'; children: ReactNode }) {
  const tones = {
    info: 'pop-outline border-border bg-surface-2 text-text',
    error: 'border-danger/40 bg-danger/10 text-danger',
    warn: 'border-warn/40 bg-warn/10 text-warn',
  }
  return (
    <div role={tone === 'error' ? 'alert' : undefined} className={`rounded-lg border px-4 py-3 text-sm ${tones[tone]}`}>
      {children}
    </div>
  )
}

export function Avatar({ url, name }: { url?: string | null; name: string }) {
  if (url) {
    return <img src={url} alt="" className="pop-thin size-8 rounded-full object-cover" referrerPolicy="no-referrer" />
  }
  return (
    <span className="pop-outline flex size-8 items-center justify-center rounded-full bg-surface-2 text-sm font-semibold">
      {name.slice(0, 1).toUpperCase()}
    </span>
  )
}

export function Badge({
  children,
  tone = 'muted',
  className = '',
}: {
  children: ReactNode
  tone?: 'muted' | 'accent' | 'ok' | 'warn' | 'danger'
  className?: string
}) {
  const tones = {
    muted: 'bg-surface-2 text-muted',
    accent: 'bg-accent/15 text-accent',
    ok: 'bg-ok/15 text-ok',
    warn: 'bg-warn/15 text-warn',
    danger: 'bg-danger/15 text-danger',
  }
  return <span className={`pop-outline rounded-full px-2 py-0.5 text-xs font-medium ${tones[tone]} ${className}`}>{children}</span>
}

export function PageTitle({
  children,
  subtitle,
  help,
  action,
}: {
  children: ReactNode
  /** A fact about what's shown (a count, whose it is). */
  subtitle?: ReactNode
  /** What the page is for: a tooltip on its title. */
  help?: ReactNode
  /** At the right of the title: making something new, say. */
  action?: ReactNode
}) {
  return (
    <div className="mb-6">
      <div className="flex items-center justify-between gap-4">
        <h1 className="text-2xl font-bold tracking-tight">{help ? <Help text={help}>{children}</Help> : children}</h1>
        {action}
      </div>
      {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
    </div>
  )
}

/** A curved "go back" arrow for undo buttons (the ↶ character is missing from many fonts). */
export function UndoIcon({ className = 'size-3.5' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className={`shrink-0 ${className}`}
    >
      <path d="M5.5 3 2.5 6l3 3" />
      <path d="M2.5 6h7a4 4 0 0 1 0 8H7" />
    </svg>
  )
}

/** A thin bar for something that's under way: how much of it is done. */
export function ProgressBar({ label, done, total }: { label: string; done: number; total: number }) {
  return (
    <div
      className="h-1.5 overflow-hidden rounded-full bg-surface-2"
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={total || undefined}
      aria-valuenow={total ? done : undefined}
    >
      <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${total ? (done / total) * 100 : 5}%` }} />
    </div>
  )
}

/** Two columns of cards side by side, each as tall as its own cards (so a short card never
 * stretches to match its neighbour). On a narrow screen they're one column: the left's cards,
 * then the right's. */
export function Columns({ left, right }: { left: ReactNode; right: ReactNode }) {
  return (
    <div className={cardGrid}>
      <div className="min-w-0 space-y-4 empty:hidden">{left}</div>
      <div className="min-w-0 space-y-4 empty:hidden">{right}</div>
    </div>
  )
}
