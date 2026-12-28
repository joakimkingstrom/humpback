import { describePopularity, type Among } from '../popularity'
import { Tooltip } from './Tooltip'

/**
 * How popular something is, as a small bar: a track among its artist’s, or anything among the
 * library’s (0 to 100). What it means and the listeners behind it are in its tooltip. A dash
 * where nobody has counted.
 */
export function PopularityBar({
  value,
  among,
  lastfm,
  listenbrainz,
}: {
  value: number | null | undefined
  among: Among
  lastfm?: number | null
  listenbrainz?: number | null
}) {
  const said = describePopularity(value, among, { lastfm, listenbrainz })
  return (
    <Tooltip content={said} className={`w-14 shrink-0 items-center ${value == null ? '' : 'py-1.5'}`}>
      {value == null ? (
        <span className="w-full text-right text-xs text-muted">{said ? <span aria-label={said}>–</span> : '–'}</span>
      ) : (
        <span role="img" aria-label={said} className="block h-1.5 w-full overflow-hidden rounded-full bg-text/10">
          <span className="block h-full rounded-full bg-accent/70" style={{ width: `${Math.max(4, Math.min(100, value))}%` }} />
        </span>
      )}
    </Tooltip>
  )
}
