import { useId } from 'react'
import type { SoundBar } from '../player/soundCurve'

/** The sound curve's bars, inside an SVG 1000 wide: mirrored about the line at 1 (a box 2
 * tall, now playing's) or rising from the line at the bottom (a box 1 tall). What's played is
 * at full strength, the rest faint, filled from the left as the plain curve is (the bar
 * that's playing part lit). A bar with no colour of its own (no energy curve) takes the
 * accent colour. */
export function SoundBars({ bars, done, mirrored = false }: { bars: SoundBar[]; done: number; mirrored?: boolean }) {
  const clip = useId()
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
      </defs>
      <g data-testid="sound-bars-to-come" opacity={0.38}>
        {rects}
      </g>
      <g data-testid="sound-bars-played" clipPath={`url(#${clip})`}>
        {rects}
      </g>
    </g>
  )
}
