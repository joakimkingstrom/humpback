import { useId } from 'react'
import type { SoundBar } from '../player/soundCurve'

/** The sound curve's bars, inside an SVG 1000 wide: mirrored about the line at 1 (a box 2
 * tall, now playing's) or rising from the line at the bottom (a box 1 tall). What's played is
 * at full strength, the rest faint, filled from the left as the plain curve is (the bar
 * that's playing part lit). A bar with no colour of its own (no energy curve) takes the
 * accent colour. Behind them, the plain curve (`curve`, its path in the same box) in their
 * colours along the track (`stops`, faded from one to the next; the accent colour without),
 * faint, and a little stronger where it's played: the track's shape shows where the bars are
 * thin or pale. */
/** How strongly the plain curve shows behind the bars: what's to come, and what's played. */
const BEHIND = 0.2
const BEHIND_PLAYED = 0.34

export function SoundBars({
  bars,
  done,
  mirrored = false,
  curve,
  stops = [],
}: {
  bars: SoundBar[]
  done: number
  mirrored?: boolean
  curve?: string
  stops?: { offset: number; colour: string }[]
}) {
  const clip = useId()
  const colours = useId()
  const behind = stops.length ? { fill: `url(#${colours})` } : undefined
  const rects = bars.map((b, i) => (
    <rect
      key={i}
      x={b.x}
      y={1 - b.height}
      width={b.width}
      height={mirrored ? b.height * 2 : b.height}
      className={b.fill ? undefined : 'fill-accent'}
      style={{ fill: b.fill ?? undefined }}
    />
  ))
  return (
    <g data-testid="sound-bars">
      <defs>
        <clipPath id={clip}>
          <rect x={0} y={-1} width={Math.max(0, Math.min(1, done)) * 1000} height={4} />
        </clipPath>
        {stops.length > 0 && (
          <linearGradient id={colours} gradientUnits="userSpaceOnUse" x1={0} x2={1000} y1={0} y2={0}>
            {stops.map((stop) => (
              <stop key={stop.offset} offset={stop.offset} stopColor={stop.colour} />
            ))}
          </linearGradient>
        )}
      </defs>
      {curve && (
        <g data-testid="sound-curve-behind" className={behind ? undefined : 'fill-accent'}>
          <path d={curve} style={behind} opacity={BEHIND} />
          <path d={curve} style={behind} opacity={BEHIND_PLAYED} clipPath={`url(#${clip})`} />
        </g>
      )}
      <g data-testid="sound-bars-to-come" opacity={0.38}>
        {rects}
      </g>
      <g data-testid="sound-bars-played" clipPath={`url(#${clip})`}>
        {rects}
      </g>
    </g>
  )
}
