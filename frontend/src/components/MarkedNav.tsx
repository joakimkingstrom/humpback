import type { ReactNode } from 'react'
import { useSlidingMarker } from './slidingPill'

/** A nav whose page you're on is marked by one marker that slides to the next (see
 * useSlidingMarker): `at`, the page; `look`, the marker's classes. */
export function MarkedNav({
  at,
  look,
  label,
  className = '',
  children,
}: {
  at: unknown
  look: string
  label: string
  className?: string
  children: ReactNode
}) {
  const marker = useSlidingMarker<HTMLElement>(at, look)
  return (
    <nav ref={marker.box} aria-label={label} className={`relative ${className}`}>
      {marker.node}
      {children}
    </nav>
  )
}
