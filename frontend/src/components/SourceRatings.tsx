import { formatCount } from '../format'
import { Tooltip } from './Tooltip'

export type SourceRating = {
  source: string
  rating: number
  votes: number
  url: string | null
  network?: boolean
  friend?: string | null
}

/** How sources (CritiqueBrainz, Discogs) rate an album, each linking to its page there:
 * on the album's page and in Play's About. */
export function SourceRatings({ ratings, dot = false }: { ratings: SourceRating[] | undefined; dot?: boolean }) {
  return (
    <>
      {(ratings ?? []).map((r) => (
        <span key={r.source} className="inline-flex items-center gap-x-2">
          {dot && <span className="text-muted">·</span>}
          <Tooltip
            content={`Rated by ${formatCount(r.votes)} at ${r.source}${r.friend ? `, via ${r.friend}` : r.network ? ', via humpback.network' : ''}`}
          >
            {r.url ? (
              <a href={r.url} target="_blank" rel="noopener noreferrer" className="hover:text-text">
                {r.source} {r.rating.toFixed(1)}/10
              </a>
            ) : (
              <span>
                {r.source} {r.rating.toFixed(1)}/10
              </span>
            )}
          </Tooltip>
        </span>
      ))}
    </>
  )
}
