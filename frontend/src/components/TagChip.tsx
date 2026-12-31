import { useState } from 'react'
import { Link } from 'react-router'
import type { Schemas } from '../api/client'
import { KIND_LABELS, KIND_ORDER } from '../tagKinds'

/** Genres in the accent colour, styles outlined, moods soft and italic, countries plain. */
const TONES: Record<string, string> = {
  genre: 'bg-accent/15 text-accent hover:bg-accent/25',
  style: 'border border-border text-text hover:border-accent/60',
  mood: 'bg-surface-2 italic text-muted hover:text-text',
  country: 'bg-surface-2 text-muted hover:text-text',
}

/** A genre, style, mood or country, linked to its page in the library. */
export function TagChip({
  tag,
  showCount = false,
}: {
  tag: Pick<Schemas['TagOut'], 'id' | 'kind' | 'name'> & { count?: number | null }
  showCount?: boolean
}) {
  const kind = KIND_LABELS[tag.kind] ?? tag.kind
  return (
    <Link
      to={`/library/tags/${tag.id}`}
      title={kind}
      aria-label={`${kind}: ${tag.name}`}
      className={`pop-outline inline-block rounded-full px-2 py-0.5 text-xs font-medium ${TONES[tag.kind] ?? TONES.country}`}
    >
      {tag.name}
      {showCount && tag.count ? <span className="ml-1 opacity-70 tabular-nums">{tag.count}</span> : null}
    </Link>
  )
}

/** How many tags an artist's or an album's page starts with, and how many more there have to
 * be for hiding them to be worth a button. */
const SHOWN = 6
const WORTH_HIDING = 3

/** A name as it's compared: "Emo-Pop" and "Emo Pop" are one, whether a genre or a style. */
const plain = (name: string) => name.toLowerCase().replace(/[^\p{L}\p{N}&]+/gu, '')

/** The few tags to start with: four genres (or styles) and two moods, where there are any, and
 * whatever comes next to fill the row. */
function firstTags(tags: Schemas['TagOut'][]): Schemas['TagOut'][] {
  const isMood = (t: Schemas['TagOut']) => t.kind === 'mood'
  const chosen = new Set([
    ...tags.filter((t) => !isMood(t) && t.kind !== 'country').slice(0, SHOWN - 2),
    ...tags.filter(isMood).slice(0, 2),
  ])
  for (const t of tags) if (chosen.size < SHOWN) chosen.add(t)
  return tags.filter((t) => chosen.has(t))
}

/** An item's tags, genres first: a few, and the rest when asked for. A style with a genre's
 * name is said once. */
export function TagChips({ tags, showCount = false }: { tags: Schemas['TagOut'][]; showCount?: boolean }) {
  const [all, setAll] = useState(false)
  if (!tags.length) return null
  const seen = new Set<string>()
  const sorted = [...tags]
    .sort((a, b) => KIND_ORDER.indexOf(a.kind) - KIND_ORDER.indexOf(b.kind))
    .filter((t) => !seen.has(plain(t.name)) && seen.add(plain(t.name)))
  const long = sorted.length >= SHOWN + WORTH_HIDING
  const shown = long && !all ? firstTags(sorted) : sorted
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {shown.map((t) => (
        <TagChip key={t.id} tag={t} showCount={showCount} />
      ))}
      {long && (
        <button
          type="button"
          aria-expanded={all}
          onClick={() => setAll((a) => !a)}
          className="rounded-full px-2 py-0.5 text-xs font-medium text-accent hover:underline"
        >
          {all ? 'Fewer' : `${sorted.length - shown.length} more`}
        </button>
      )}
    </div>
  )
}
