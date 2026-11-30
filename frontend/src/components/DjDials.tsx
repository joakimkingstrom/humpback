import type { CSSProperties } from 'react'
import type { Schemas } from '../api/client'

export type DialValues = Required<Schemas['Dials']>
export const NO_DIALS: DialValues = { popularity: 0, rating: 0, energy: 0 }

type DialName = keyof DialValues

/** Each dial's five positions, -2 to 2, as words. */
const DIALS: { name: DialName; label: string; positions: [string, string, string, string, string] }[] = [
  { name: 'energy', label: 'Energy', positions: ['Very calm', 'Calmer', 'Any', 'Livelier', 'Loud as hell'] },
  { name: 'popularity', label: 'Popularity', positions: ['Deep cuts', 'More deep cuts', 'Even', 'More hits', 'The hits'] },
  { name: 'rating', label: 'Your rating', positions: ['Lower rated', 'Lean lower', 'Even', 'Lean higher', 'Your favourites'] },
]

/** One dial: a five-step slider, its ends named, filled from the middle out. */
function Dial({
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

/** The DJ dials: which way a shuffled pick leans. They only change how likely songs are, so
 * a few others still mix in (except at the far ends of energy). */
export function DjDials({
  value,
  onChange,
  shuffled,
  limited,
}: {
  value: DialValues
  onChange: (value: DialValues) => void
  /** Only a shuffled pick leans (Shuffle, or A–Z, which sorts one). */
  shuffled: boolean
  /** Without a size, every matching song is in, so only energy's far ends change anything. */
  limited: boolean
}) {
  const any = value.energy !== 0 || value.popularity !== 0 || value.rating !== 0
  return (
    <section aria-label="DJ dials" className="space-y-3 rounded-xl border border-border p-3">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-sm font-semibold">DJ dials</h3>
        {any && (
          <button type="button" onClick={() => onChange(NO_DIALS)} className="text-xs text-accent hover:underline">
            Back to the middle
          </button>
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        {DIALS.map((d) => (
          <Dial
            key={d.name}
            label={d.label}
            positions={d.positions}
            value={value[d.name]}
            disabled={!shuffled}
            onChange={(v) => onChange({ ...value, [d.name]: v })}
          />
        ))}
      </div>
      <p className="text-xs text-muted">
        {!shuffled
          ? 'The dials lean a shuffled pick: choose Shuffle or A–Z to use them.'
          : !limited && any
            ? 'With every matching song in, only the far ends of Energy change anything: choose a size to let the dials pick.'
            : 'They lean the pick rather than filter it, so a few others still mix in. Energy comes from the moods, styles and genres Plex has for each song, its album and its artist; at its far ends, songs clearly the other way are left out.'}
      </p>
    </section>
  )
}
