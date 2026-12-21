import type { ReactNode } from 'react'
import { useSlidingPill } from './slidingPill'
import { Tooltip } from './Tooltip'

/** A button with its tooltip (none: just the button). */
function Tipped({ tip, grow = true, children }: { tip?: string; grow?: boolean; children: ReactNode }) {
  return tip ? (
    <Tooltip content={tip} className={grow ? 'flex flex-1' : 'flex'}>
      {children}
    </Tooltip>
  ) : (
    <>{children}</>
  )
}

/**
 * A row of toggle buttons for picking one of a few options. Same height and border as the
 * site's dropdowns (Select), so they line up in toolbars.
 */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
  className = '',
  size = 'md',
  prefix,
  tips,
  slide = false,
}: {
  value: T
  /** Each one's key and what's on it: words, or an icon (its tooltip is then its name too). */
  options: [T, ReactNode][]
  /** What each one means, as its tooltip. */
  tips?: Partial<Record<T, string>>
  onChange: (value: T) => void
  label: string
  /** e.g. "w-full" to stretch the buttons across a row. */
  className?: string
  /** sm: compact, to sit beside a small dropdown in a narrow column. */
  size?: 'sm' | 'md'
  /** A word before the buttons, inside the same box ("Show"), saying what they choose (left
   * out on narrow windows, where the room is the buttons'). */
  prefix?: string
  /** The chosen one in the accent colour, on a pill that slides to it (as the header's
   * Explore and Play). */
  slide?: boolean
}) {
  const pill = useSlidingPill<HTMLDivElement>(slide, value)
  return (
    <div
      ref={pill.box}
      className={`pop-seg seg-morph relative inline-flex rounded-lg border border-border bg-surface-2 p-0.5 ${className}`}
      data-size={size}
      data-slide={slide || undefined}
      role="group"
      aria-label={label}
    >
      {pill.node}
      {prefix && (
        <span className={`flex items-center pl-2.5 pr-1.5 text-muted max-sm:hidden ${size === 'sm' ? 'text-xs' : 'text-sm'}`} aria-hidden>
          {prefix}
        </span>
      )}
      {options.map(([key, text]) => (
        <Tipped key={key} tip={tips?.[key]}>
          <button
            type="button"
            aria-pressed={key === value}
            aria-label={typeof text === 'string' ? undefined : tips?.[key]}
            onClick={() => onChange(key)}
            className={`flex-1 whitespace-nowrap rounded-md font-medium ${size === 'sm' ? 'px-2 py-1 text-xs' : 'px-3 py-1.5 text-sm'} ${
              slide
                ? `relative z-[1] transition-colors duration-300 motion-reduce:transition-none ${key === value ? 'text-on-accent' : 'text-muted hover:text-text'}`
                : key === value
                  ? 'bg-surface text-text shadow-sm'
                  : 'text-muted hover:text-text'
            }`}
          >
            {text}
          </button>
        </Tipped>
      ))}
    </div>
  )
}

/**
 * The same look, for choices that can be combined: each button on or off by itself (a
 * wrapping row where there are many).
 */
export function Toggles<T extends string>({
  on,
  options,
  onToggle,
  label,
  tips,
  disabled,
}: {
  on: T[]
  options: [T, ReactNode][]
  onToggle: (value: T, on: boolean) => void
  label: string
  tips?: Partial<Record<T, string>>
  /** Ones that can't be had just now (their tooltip says why). */
  disabled?: Partial<Record<T, boolean>>
}) {
  return (
    <div
      className="pop-seg inline-flex flex-wrap gap-0.5 rounded-lg border border-border bg-surface-2 p-0.5"
      role="group"
      aria-label={label}
    >
      {options.map(([key, text]) => {
        const pressed = on.includes(key)
        return (
          <Tipped key={key} tip={tips?.[key]} grow={false}>
            <button
              type="button"
              aria-pressed={pressed}
              aria-label={typeof text === 'string' ? undefined : tips?.[key]}
              disabled={disabled?.[key]}
              onClick={() => onToggle(key, !pressed)}
              className={`whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium disabled:pointer-events-none disabled:opacity-35 ${pressed ? 'bg-surface text-text shadow-sm' : 'text-muted enabled:hover:text-text'}`}
            >
              {text}
            </button>
          </Tipped>
        )
      })}
    </div>
  )
}
