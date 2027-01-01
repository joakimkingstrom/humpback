import { PageName } from '../pageName'
import { useContext, useState, type ButtonHTMLAttributes, type MouseEvent, type ReactNode } from 'react'
import { useCardOpen } from './cardOpen'
import { CardFolded, type CardEdit } from './cardEditing'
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

/**
 * Something with an explanation: the explanation shows in a tooltip on hovering it (or on
 * reaching it by keyboard or a tap), and the help cursor says there is one. For help
 * texts, which never take room on the page or cover what's clickable.
 */
export function Help({ text, children, className = '' }: { text: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Tooltip content={text}>
      <span
        tabIndex={0}
        className={`cursor-help rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${className}`}
      >
        {children}
      </span>
    </Tooltip>
  )
}

/** The arrow beside what opens and closes: pointing down while open. */
export function FoldChevron({ open }: { open: boolean }) {
  return (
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
  shown,
  editable = false,
  edit,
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
  /** A collapsible card's part that's there open or closed, under its header (a switch, say). */
  shown?: ReactNode
  /** Set up already: its `EditFields` are folded away, and an Edit button in the header opens
   * them. */
  editable?: boolean
  /** The Edit button's state, from `useCardEdit` in the card's component (to fold the fields
   * again once saved); the card keeps its own without it. */
  edit?: CardEdit
}) {
  const [open, toggle] = useCardOpen(collapsible)
  const [ownEditing, setOwnEditing] = useState(false)
  const [editing, setEditing] = edit ? [edit.editing, edit.setEditing] : [ownEditing, setOwnEditing]
  const folded = editable && !editing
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
      {(title || action || summary || editable) && (
        <header
          onClick={collapsible && open ? clicked : undefined}
          className={`flex items-center justify-between gap-3 ${open || shown ? (plain ? 'mb-2' : 'mb-4') : ''} ${collapsible && open ? 'group cursor-pointer' : ''}`}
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
                  <FoldChevron open={open} />
                  {title}
                </button>
              ) : help ? (
                <Help text={help}>{title}</Help>
              ) : (
                title
              )}
            </h2>
          )}
          {open && editable ? (
            <div className="flex items-center gap-2">
              <EditButton editing={editing} onClick={() => setEditing(!editing)} />
              {action}
            </div>
          ) : open ? (
            action
          ) : (
            summary
          )}
        </header>
      )}
      {shown}
      <CardFolded.Provider value={folded}>{open && (shown ? <div className="mt-4">{children}</div> : children)}</CardFolded.Provider>
    </section>
  )
}

function EditButton({ editing, onClick }: { editing: boolean; onClick: () => void }) {
  return (
    <Tooltip content={editing ? 'Done editing' : 'Edit'}>
      <button
        type="button"
        aria-label="Edit"
        aria-pressed={editing}
        onClick={onClick}
        className={`pop-round flex size-8 items-center justify-center rounded-full hover:bg-surface-2 ${editing ? 'text-accent' : 'text-muted hover:text-text'}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-[18px]"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
        </svg>
      </button>
    </Tooltip>
  )
}

/**
 * A card's fields for changing what's set up: shown until it's set up, then folded away until
 * the card's Edit button (`editable` on the card) opens them, gliding open.
 */
export function EditFields({ children, className = '' }: { children: ReactNode; className?: string }) {
  if (useContext(CardFolded)) return null
  return <Unfold className={className}>{children}</Unfold>
}

/** What's just been shown, gliding open downwards (put it in when it opens). */
export function Unfold({ children, className = '' }: { children: ReactNode; className?: string }) {
  return (
    <div className="grid grid-rows-[1fr] transition-[grid-template-rows] duration-300 ease-out starting:grid-rows-[0fr] motion-reduce:transition-none">
      {/* (Room round it, so the fields' focus rings aren't cut off.) */}
      <div className={`-m-1 min-h-0 overflow-hidden p-1 ${className}`}>{children}</div>
    </div>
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
  name,
}: {
  children: ReactNode
  /** The page's name in the window's title, where the title isn't just words. */
  name?: string
  /** A fact about what's shown (a count, whose it is). */
  subtitle?: ReactNode
  /** What the page is for: a tooltip on its title. */
  help?: ReactNode
  /** At the right of the title: making something new, say. */
  action?: ReactNode
}) {
  return (
    <div className="mb-6">
      <PageName name={name ?? (typeof children === 'string' ? children : null)} level="heading" />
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

/** A checkbox's box, in the app's own look (the button around it says what it is, with
 * role="checkbox" and aria-checked). `mixed`: some of what it stands for, not all. */
export function CheckBox({ on, mixed = false, dim = false }: { on: boolean; mixed?: boolean; dim?: boolean }) {
  const filled = on || mixed
  return (
    <span
      aria-hidden
      className={`flex size-4 shrink-0 items-center justify-center rounded border ${filled ? 'border-accent bg-accent text-on-accent' : 'border-border bg-surface-2'} ${dim ? 'opacity-50' : ''}`}
    >
      {filled && (
        <svg
          viewBox="0 0 24 24"
          className="size-3"
          fill="none"
          stroke="currentColor"
          strokeWidth={3.5}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d={mixed && !on ? 'M6 12h12' : 'm5 12 5 5 9-10'} />
        </svg>
      )}
    </span>
  )
}
