import { useState, type KeyboardEvent } from 'react'
import { DISLIKE, EMPTY_STAR, liked, useRatingScale } from './ratingScale'

const STAR = 'M10 1.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L10 14.9l-5.2 2.7 1-5.8L1.5 7.7l5.9-.9z'

function Star({ fill, size }: { fill: number; size: string }) {
  // fill: 0, 0.5 or 1
  return (
    <svg viewBox="0 0 20 20" className={size} aria-hidden>
      <path d={STAR} fill="currentColor" opacity={EMPTY_STAR} />
      {fill > 0 && <path d={STAR} fill="currentColor" style={fill < 1 ? { clipPath: 'inset(0 50% 0 0)' } : undefined} />}
      {/* (Its edge, where a style draws one.) */}
      <path d={STAR} className="pop-shape" fill="none" stroke="none" strokeLinejoin="round" />
    </svg>
  )
}

/** A thumb, up or down: likes and dislikes (You → Profile → Ratings). */
export function Thumb({ down = false, filled = false, size = 'size-5' }: { down?: boolean; filled?: boolean; size?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={size}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <g transform={down ? 'matrix(1 0 0 -1 0 24)' : undefined}>
        <path d="M3 10h4v10H3z" fill={filled ? 'currentColor' : 'none'} />
        <path
          d="M7 10l3.6-6.4c1.4 0 2.6 1.2 2.3 2.6L12.3 10H19a2 2 0 0 1 2 2.3l-1.2 5.9A2.2 2.2 0 0 1 17.6 20H7"
          fill={filled ? 'currentColor' : 'none'}
          fillOpacity={filled ? 0.35 : undefined}
        />
      </g>
    </svg>
  )
}

/** Likes and dislikes: a like saves the person's chosen stars, a dislike one star; pressing
 * the one that's on clears it. */
function Thumbs({
  value,
  onChange,
  label,
  size,
  disabled,
  like,
}: {
  value: number | null | undefined
  onChange: (value: number | null) => void
  label: string
  size: string
  disabled: boolean
  like: number
}) {
  const up = value ? liked(value) : false
  const down = value ? !liked(value) : false
  const button = (on: boolean) =>
    `inline-flex rounded p-0.5 focus-visible:outline-2 ${on ? 'text-accent' : 'text-muted hover:text-text'} ${disabled ? 'opacity-50' : 'cursor-pointer'}`
  return (
    <span role="group" aria-label={label} className="inline-flex shrink-0 items-center gap-1">
      {/* (Down first, then up: as the iPhone app has them.) */}
      <button
        type="button"
        aria-label="Dislike"
        aria-pressed={down}
        disabled={disabled}
        onClick={() => onChange(down ? null : DISLIKE)}
        className={button(down)}
      >
        <Thumb down filled={down} size={size} />
      </button>
      <button
        type="button"
        aria-label="Like"
        aria-pressed={up}
        disabled={disabled}
        onClick={() => onChange(up ? null : like)}
        className={button(up)}
      >
        <Thumb filled={up} size={size} />
      </button>
    </span>
  )
}

/**
 * Interactive rating on a 0-10 scale, as the person rates: five stars with halves (click the
 * left or right half of a star), five whole stars, or likes and dislikes. Clicking the current
 * rating clears it. Keyboard: arrows step by half a star (a whole one with whole stars), 1-5 set
 * whole stars (Shift for the half below), 0 / Delete clears.
 */
export function StarRating(props: {
  value: number | null | undefined
  onChange: (value: number | null) => void
  label: string
  size?: string
  disabled?: boolean
}) {
  const { scale, like } = useRatingScale()
  if (scale === 'thumbs') {
    return <Thumbs {...props} size={props.size ?? 'size-5'} disabled={props.disabled ?? false} like={like} />
  }
  return <Stars5 {...props} whole={scale === 'whole'} />
}

function Stars5({
  value,
  onChange,
  label,
  size = 'size-5',
  disabled = false,
  whole,
}: {
  value: number | null | undefined
  onChange: (value: number | null) => void
  label: string
  size?: string
  disabled?: boolean
  whole: boolean
}) {
  const [hover, setHover] = useState<number | null>(null)
  const shown = hover ?? value ?? 0

  const set = (next: number | null) => {
    if (disabled) return
    onChange(next !== null && next === value ? null : next)
  }

  const onKey = (e: KeyboardEvent) => {
    const current = value ?? 0
    let next: number | null | undefined
    const step = whole ? 2 : 1
    if (e.key === 'ArrowRight') next = Math.min(10, (whole ? Math.floor(current / 2) * 2 : current) + step)
    else if (e.key === 'ArrowLeft') next = Math.max(step, (whole ? Math.ceil(current / 2) * 2 : current) - step)
    else if (/^[1-5]$/.test(e.key)) next = Number(e.key) * 2 - (e.shiftKey && !whole ? 1 : 0)
    else if (e.key === '0' || e.key === 'Delete' || e.key === 'Backspace') next = null
    if (next !== undefined) {
      e.preventDefault()
      if (!disabled) onChange(next)
    }
  }

  return (
    <span
      role="slider"
      tabIndex={disabled ? -1 : 0}
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={5}
      aria-valuenow={(value ?? 0) / 2}
      aria-valuetext={value ? `${value / 2} out of 5 stars` : 'Unrated'}
      aria-disabled={disabled || undefined}
      onKeyDown={onKey}
      onMouseLeave={() => setHover(null)}
      // (Small stars are easier to hit: what you press reaches a little past them, mostly below,
      // where no link is.)
      className={`-mb-2 -mt-0.5 inline-flex shrink-0 items-center pb-2 pt-0.5 text-accent focus-visible:rounded focus-visible:outline-2 ${disabled ? 'opacity-50' : 'cursor-pointer'}`}
    >
      {[1, 2, 3, 4, 5].map((star) => {
        const fill = Math.max(0, Math.min(1, (shown - (star - 1) * 2) / 2))
        return (
          <span key={star} className="relative inline-flex">
            <Star fill={fill >= 1 ? 1 : fill >= 0.5 ? 0.5 : 0} size={size} />
            {/* Two hit areas per star: left = half, right = whole (whole stars: the star). */}
            {whole ? (
              <span
                className="absolute inset-x-0 -bottom-2 -top-0.5"
                onMouseEnter={() => setHover(star * 2)}
                onClick={() => set(star * 2)}
              />
            ) : (
              <>
                <span
                  className="absolute -bottom-2 -top-0.5 left-0 w-1/2"
                  onMouseEnter={() => setHover(star * 2 - 1)}
                  onClick={() => set(star * 2 - 1)}
                />
                <span
                  className="absolute -bottom-2 -top-0.5 right-0 w-1/2"
                  onMouseEnter={() => setHover(star * 2)}
                  onClick={() => set(star * 2)}
                />
              </>
            )}
          </span>
        )
      })}
    </span>
  )
}
