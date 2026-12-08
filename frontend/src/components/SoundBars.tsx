import type { SoundBar } from '../player/soundCurve'

/** The sound curve's bars, inside an SVG 1000 wide: mirrored about the line at 1 (a box 2
 * tall, now playing's) or rising from the line at the bottom (a box 1 tall). What's played is
 * at full strength, the rest faint. A bar with no colour of its own (no energy curve) takes
 * the accent colour. */
export function SoundBars({ bars, done, mirrored = false }: { bars: SoundBar[]; done: number; mirrored?: boolean }) {
  return (
    <g data-testid="sound-bars">
      {bars.map((b, i) => (
        <rect
          key={i}
          x={b.x}
          y={1 - b.height}
          width={b.width}
          height={mirrored ? b.height * 2 : b.height}
          className={b.fill ? undefined : 'fill-accent'}
          style={{ fill: b.fill ?? undefined, opacity: (b.x + b.width / 2) / 1000 <= done ? 1 : 0.38 }}
        />
      ))}
    </g>
  )
}
