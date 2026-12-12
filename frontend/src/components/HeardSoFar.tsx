import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useHeardSoFar } from '../api/stats'
import { formatCount } from '../format'
import { Notice, Spinner } from './ui'

/**
 * Heard so far: the share of the library's songs you've played (the play count or your history's,
 * scrobbles included; each song once, whatever its versions), as a ring. A click opens Tracks
 * showing the ones never played.
 */
export function HeardSoFar({ libraryId }: { libraryId: number }) {
  const found = useHeardSoFar(libraryId)
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { heard, songs, share, artists_heard, artists, albums_heard, albums } = found.data
  const r = 42
  const round = 2 * Math.PI * r
  return (
    <div className="space-y-3">
      <Link
        to="/play/tracks?played=no"
        className="group flex items-center gap-5 rounded-xl p-1 hover:bg-surface-2/60"
        aria-label={`Heard so far: ${share}%, ${formatCount(heard)} of ${formatCount(songs)} tracks. Show the ones never played`}
      >
        <svg viewBox="0 0 100 100" className="size-24 shrink-0 -rotate-90" aria-hidden>
          <circle cx="50" cy="50" r={r} fill="none" className="stroke-surface-2" strokeWidth="10" />
          <circle
            cx="50"
            cy="50"
            r={r}
            fill="none"
            className="stroke-accent transition-[stroke-dashoffset] duration-700"
            strokeWidth="10"
            strokeLinecap="round"
            strokeDasharray={round}
            strokeDashoffset={round * (1 - (songs ? heard / songs : 0))}
          />
          {/* (The ring's edges, where a style draws them.) */}
          {[r - 5, r + 5].map((edge) => (
            <circle key={edge} className="pop-shape" cx="50" cy="50" r={edge} fill="none" stroke="none" vectorEffect="non-scaling-stroke" />
          ))}
        </svg>
        <span className="min-w-0">
          <span className="block font-display text-3xl font-bold tabular-nums">{share}%</span>
          <span className="block text-sm text-muted">
            {formatCount(heard)} of {formatCount(songs)} tracks heard
          </span>
          <span className="mt-1 block text-xs text-accent group-hover:underline">The ones you haven&rsquo;t played →</span>
        </span>
      </Link>
      {/* The artists and albums too: heard when any of their tracks was. */}
      {artists > 0 && (
        <dl className="space-y-2 px-1 text-xs">
          <Part label="Artists" done={artists_heard} all={artists} />
          <Part label="Albums" done={albums_heard} all={albums} />
        </dl>
      )}
    </div>
  )
}

/** A line and its bar: how many of the artists (or albums) you've heard. */
function Part({ label, done, all }: { label: string; done: number; all: number }) {
  const share = all ? (done >= all ? 100 : Math.floor((100 * done) / all)) : 0
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2">
        <dt className="text-muted">{label}</dt>
        <dd className="tabular-nums">
          <span className="font-semibold">{share}%</span>{' '}
          <span className="text-muted">
            · {formatCount(done)} of {formatCount(all)}
          </span>
        </dd>
      </div>
      <div className="pop-thin mt-1 h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        <div
          className="h-full rounded-full bg-accent transition-[width] duration-700"
          style={{ width: `${all ? (done / all) * 100 : 0}%` }}
        />
      </div>
    </div>
  )
}
