import type { CSSProperties } from 'react'
import { useSonicStatus } from '../api/sonic'
import { dialGrid, NO_DIALS, sameDials, useDials, type DialValues } from '../dials'

export type { DialValues }

/** One dial: a five-step slider, its ends named, filled from the middle out. */
export function Dial({
  label,
  positions,
  value,
  disabled,
  onChange,
}: {
  label: string
  positions: string[]
  value: number
  disabled: boolean
  onChange: (value: number) => void
}) {
  const at = ((value + 2) / 4) * 100
  // Filled from the middle (no lean) to the thumb, either way.
  const track = `linear-gradient(to right, var(--color-border) ${Math.min(50, at)}%, var(--color-accent) ${Math.min(50, at)}%, var(--color-accent) ${Math.max(50, at)}%, var(--color-border) ${Math.max(50, at)}%)`
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between gap-3 text-sm">
        <span className="font-medium">{label}</span>
        <span className={`text-xs ${value ? 'font-semibold text-accent' : 'text-muted'}`}>{positions[value + 2]}</span>
      </div>
      <input
        type="range"
        min={-2}
        max={2}
        step={1}
        value={value}
        disabled={disabled}
        aria-label={label}
        aria-valuetext={positions[value + 2]}
        onChange={(e) => onChange(Number(e.target.value))}
        className="dial w-full"
        style={{ '--dial-track': track } as CSSProperties}
      />
      <div className="flex justify-between text-[11px] text-muted" aria-hidden>
        <span>{positions[0]}</span>
        <span>{positions[4]}</span>
      </div>
    </div>
  )
}

/** One of the server's own dials' five positions, from its two ends' names. */
function ownPositions(low: string, high: string): string[] {
  const [l, h] = [low.toLowerCase(), high.toLowerCase()]
  return [`Very ${l}`, `More ${l}`, 'Any', `More ${h}`, `Very ${h}`]
}

/** The DJ dials: which way a shuffled pick leans. They only change how likely songs are, so
 * a few others still mix in (except at the far ends of energy and heaviness). */
export function DjDials({
  serverId,
  value,
  onChange,
  own,
  onOwnChange,
  shuffled,
  limited,
}: {
  serverId: number
  value: DialValues
  onChange: (value: DialValues) => void
  /** The server's own dials (made on the Sonic page), by slug, where they can be used: those
   * in use are shown beside the four. */
  own?: Record<string, number>
  onOwnChange?: (own: Record<string, number>) => void
  /** Only a shuffled pick leans. */
  shuffled: boolean
  /** Without a size, every matching song is in, so only the far ends of energy and heaviness change anything. */
  limited: boolean
}) {
  const theirs = useSonicStatus(serverId).data?.own_dials ?? []
  const made = own && onOwnChange ? theirs : []
  const any = !sameDials(value, NO_DIALS) || made.some((d) => own?.[d.slug])
  const { dials, bySound } = useDials(serverId, value)
  const heavy = dials.some((d) => d.name === 'heavy')
  return (
    <section aria-label="DJ dials" className="space-y-3 rounded-xl border border-border p-3">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-sm font-semibold">DJ dials</h3>
        {any && (
          <button
            type="button"
            onClick={() => {
              onChange(NO_DIALS)
              onOwnChange?.({})
            }}
            className="text-xs text-accent hover:underline"
          >
            Back to the middle
          </button>
        )}
      </div>
      <div className={dialGrid(dials.length + made.length)}>
        {dials.map((d) => (
          <Dial
            key={d.name}
            label={d.label}
            positions={d.positions}
            value={value[d.name]}
            disabled={!shuffled}
            onChange={(v) => onChange({ ...value, [d.name]: v })}
          />
        ))}
        {made.map((d) => (
          <Dial
            key={d.slug}
            label={`${d.low} to ${d.high.toLowerCase()}`}
            positions={ownPositions(d.low, d.high)}
            value={own?.[d.slug] ?? 0}
            disabled={!shuffled}
            onChange={(v) => onOwnChange?.({ ...own, [d.slug]: v })}
          />
        ))}
      </div>
      <p className="text-xs text-muted">
        {!shuffled
          ? 'The dials lean a shuffled pick: choose Shuffle to use them.'
          : !limited && any
            ? `With every matching track in, only the far ends of ${heavy ? 'Energy and Heaviness change' : 'Energy changes'} anything: choose a size to let the dials pick.`
            : `They lean the pick rather than filter it, so a few others still mix in. ${
                bySound
                  ? 'Energy goes by how each track sounds, from Plekstender’s own analysis (for tracks not analysed yet, by the moods, styles and genres Plex has for them)'
                  : 'Energy comes from the moods, styles and genres Plex has for each track, its album and its artist'
              }${heavy ? '; Heaviness goes by how each track sounds, and does nothing for a track not analysed yet' : ''}. At ${
                heavy ? 'their' : 'its'
              } far ends, tracks clearly the other way are left out.${
                made.length > 0 ? ' The server’s own dials work like Heaviness.' : ''
              }`}
      </p>
    </section>
  )
}
