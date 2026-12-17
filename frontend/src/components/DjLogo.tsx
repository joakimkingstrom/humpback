import type { ReactNode } from 'react'
import type { GuestDj } from '../api/radio'

/**
 * The DJs' logos: drawn on a 48-unit square, in the text's colour with the theme's accent.
 * Where one part covers another (the key's tag, the guest list's clip), it's filled with
 * `--dj-bg`, the colour behind it (the surface by default): set it where that differs.
 * Made with the logo page's drawings (keep them the same).
 */
const MARKS: Record<GuestDj, ReactNode> = {
  bridge: (
    <>
      <g transform="translate(0 -5.5)">
        <rect x="6" y="14" width="36" height="24" rx="3" stroke="currentColor" strokeWidth="2.5" />
        <path d="M6 22.5 H42" stroke="currentColor" strokeWidth="2" />
        <rect x="16" y="20" width="4" height="5" rx="1" fill="currentColor" />
        <rect x="28" y="20" width="4" height="5" rx="1" fill="currentColor" />
        <path d="M12 38 V40.5 M36 38 V40.5" stroke="currentColor" strokeWidth="2" />
        <circle cx="12" cy="42.5" r="2.4" fill="currentColor" />
        <circle cx="36" cy="42.5" r="2.4" fill="currentColor" />
        <path d="M6 21 V17 A3 3 0 0 1 9 14 H13 V17 H9 V21 Z" fill="var(--color-accent)" />
        <path d="M42 21 V17 A3 3 0 0 0 39 14 H35 V17 H39 V21 Z" fill="var(--color-accent)" />
        <path d="M6 31 V35 A3 3 0 0 0 9 38 H13 V35 H9 V31 Z" fill="var(--color-accent)" />
        <path d="M42 31 V35 A3 3 0 0 1 39 38 H35 V35 H39 V31 Z" fill="var(--color-accent)" />
      </g>
    </>
  ),
  stretch: (
    <>
      <circle cx="20" cy="24" r="14.5" stroke="currentColor" strokeWidth="2.5" />
      <circle cx="20" cy="24" r="6.5" stroke="currentColor" strokeWidth="2.5" />
      <path d="M20 13 A11 11 0 0 1 31 24" stroke="var(--color-accent)" strokeWidth="2.5" />
      <path d="M20 39.75 V39 A15 15 0 0 0 28.59 36.3 H43.5 L42 38 L43.5 39.75 Z" fill="currentColor" />
    </>
  ),
  freeze: (
    <>
      <circle cx="23.78" cy="18.00" r="5.59" stroke="var(--color-accent)" strokeWidth="2.5" />
      <path d="M19.82 21.96 L4.00 37.78 M4.72 37.06 L7.74 40.08 M8.32 33.46 L10.90 36.05 " stroke="var(--color-accent)" strokeWidth="2.5" />
      <path
        d="M24.89 13.40 Q24.75 10.22 27.69 11.44 L40.18 16.62 Q43.12 17.84 43.26 21.02 L43.86 34.54 Q44.00 37.72 41.06 36.50 L28.57 31.31 Q25.63 30.09 25.49 26.91 Z"
        fill="var(--dj-bg, var(--color-surface))"
        stroke="currentColor"
        strokeWidth="2.5"
      />
      <circle cx="29.18" cy="16.55" r="2.80" fill="var(--dj-bg, var(--color-surface))" stroke="currentColor" strokeWidth="1.5" />
      <path d="M21.68 12.81 A5.59 5.59 0 0 1 29.16 19.52" stroke="var(--color-accent)" strokeWidth="2.5" strokeLinecap="butt" />
      <path d="M31.89 15.83 A2.80 2.80 0 0 1 26.48 17.28" stroke="currentColor" strokeWidth="1.5" />
      <g transform="rotate(-10 35.65 24.19)">
        <path d="M36.33 18.21 A6 6 0 1 0 41.40 26.64 A4.92 4.92 0 0 1 36.33 18.21 Z" fill="var(--color-accent)" />
      </g>
    </>
  ),
  contempo: (
    <>
      <path d="M24 3 V12" stroke="currentColor" strokeWidth="2.5" />
      <rect x="25.2" y="17.2" width="3.6" height="3.6" fill="var(--color-accent)" />
      <rect x="13.4" y="22.4" width="3.6" height="3.6" fill="var(--color-accent)" />
      <rect x="25.2" y="27.6" width="3.6" height="3.6" fill="var(--color-accent)" opacity="0.55" />
      <rect x="19.4" y="32.8" width="3.6" height="3.6" fill="var(--color-accent)" opacity="0.55" />
      <path
        d="M13.45 16.8 H34.55 M10.71 21.6 H37.29 M10.02 26.8 H37.98 M11.35 32 H36.65 M15.34 37 H32.66 M24 12 V40"
        stroke="currentColor"
        strokeWidth="1.5"
      />
      <ellipse cx="24" cy="26" rx="6" ry="14" stroke="currentColor" strokeWidth="1.5" />
      <ellipse cx="24" cy="26" rx="11" ry="14" stroke="currentColor" strokeWidth="1.5" />
      <circle cx="24" cy="26" r="14" stroke="currentColor" strokeWidth="2.5" />
      <path
        d="M41 4 L42.2 7.8 L46 9 L42.2 10.2 L41 14 L39.8 10.2 L36 9 L39.8 7.8 Z M6 38 L6.8 40.2 L9 41 L6.8 41.8 L6 44 L5.2 41.8 L3 41 L5.2 40.2 Z"
        fill="var(--color-accent)"
      />
    </>
  ),
  twofer: (
    <>
      <g transform="translate(-3.2 0.5)">
        <g transform="translate(20.3 20) scale(0.86) translate(-21 -20)">
          <path
            d="M21 2.5 C26 7.5 28.5 11.5 28.5 15.5 C28.5 19.5 25.5 22 21 22 C16.5 22 13.5 19.5 13.5 15.5 C13.5 12.5 15.5 10 17.2 7.8 C17.7 10.6 19 12.4 20.4 12.4 C19.8 9.2 19.9 5.8 21 2.5 Z"
            fill="var(--color-accent)"
          />
          <path
            d="M21 12 C23 14 24.3 15.8 24.3 17.6 C24.3 19.6 22.8 20.6 21 20.6 C19.2 20.6 17.7 19.6 17.7 17.6 C17.7 15.8 19 14 21 12 Z"
            fill="var(--dj-bg, var(--color-surface))"
          />
        </g>
        <rect
          x="15"
          y="18.5"
          width="10.6"
          height="9"
          rx="1"
          fill="var(--dj-bg, var(--color-surface))"
          stroke="currentColor"
          strokeWidth="2.2"
        />
        <circle cx="17.6" cy="21.8" r="0.9" fill="currentColor" />
        <circle cx="20.3" cy="21.8" r="0.9" fill="currentColor" />
        <circle cx="23" cy="21.8" r="0.9" fill="currentColor" />
        <circle cx="17.6" cy="24.8" r="0.9" fill="currentColor" />
        <circle cx="20.3" cy="24.8" r="0.9" fill="currentColor" />
        <circle cx="23" cy="24.8" r="0.9" fill="currentColor" />
        <circle cx="28.6" cy="23.6" r="2.2" stroke="currentColor" strokeWidth="2" />
        <path
          d="M32 28 V18.5 A2 2 0 0 1 34 16.5 H37 A2 2 0 0 1 39 18.5 V28 Z"
          stroke="currentColor"
          strokeWidth="2.5"
          transform="rotate(16 32 28)"
        />
        <path d="M14 28 H32 V40.5 A3 3 0 0 1 29 43.5 H17 A3 3 0 0 1 14 40.5 Z" stroke="currentColor" strokeWidth="2.5" />
        <path d="M14 31.5 H32" stroke="currentColor" strokeWidth="2" />
      </g>
    </>
  ),
  groupie: (
    <>
      <path d="M11 3 L22 17 M37 3 L26 17" stroke="currentColor" strokeWidth="2.5" />
      <rect x="20" y="15.5" width="8" height="6" rx="1.5" stroke="currentColor" strokeWidth="2" />
      <rect x="11" y="21.5" width="26" height="23" rx="3" stroke="currentColor" strokeWidth="2.5" />
      <rect x="14.5" y="25.5" width="19" height="6" rx="1" fill="var(--color-accent)" />
      <path d="M15.5 36 H32.5 M15.5 40.5 H26" stroke="currentColor" strokeWidth="2" />
    </>
  ),
  friends: (
    <>
      <rect x="8" y="8" width="27" height="36" rx="3" stroke="currentColor" strokeWidth="2.5" />
      <rect
        x="15.5"
        y="4.5"
        width="12"
        height="6.5"
        rx="2"
        fill="var(--dj-bg, var(--color-surface))"
        stroke="currentColor"
        strokeWidth="2.5"
      />
      <path d="M13 19 H29 M13 25 H29 M13 31 H22" stroke="currentColor" strokeWidth="2" />
      <circle cx="34" cy="35" r="8.5" fill="var(--color-accent)" stroke="var(--dj-bg, var(--color-surface))" strokeWidth="2.5" />
      <path d="M34 31 V39 M30 35 H38" stroke="var(--dj-bg, var(--color-surface))" strokeWidth="2.6" />
    </>
  ),
}

export function DjLogo({ dj, className = 'size-7' }: { dj: GuestDj; className?: string }) {
  return (
    <svg viewBox="0 0 48 48" fill="none" strokeLinecap="round" strokeLinejoin="round" className={`shrink-0 ${className}`} aria-hidden>
      {MARKS[dj]}
    </svg>
  )
}
