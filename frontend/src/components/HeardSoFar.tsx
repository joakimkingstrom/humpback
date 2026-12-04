import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useHeardSoFar } from '../api/stats'
import { formatCount } from '../format'
import { Notice, Spinner } from './ui'

/**
 * Heard so far: the share of the library's songs you've played (Plex's plays or your history's,
 * scrobbles included; each song once, whatever its versions), as a ring. A click opens Tracks
 * showing the ones never played.
 */
export function HeardSoFar({ serverId }: { serverId: number }) {
  const found = useHeardSoFar(serverId)
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { heard, songs, share } = found.data
  const r = 42
  const round = 2 * Math.PI * r
  return (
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
      </svg>
      <span className="min-w-0">
        <span className="block font-display text-3xl font-bold tabular-nums">{share}%</span>
        <span className="block text-sm text-muted">
          {formatCount(heard)} of {formatCount(songs)} tracks heard
        </span>
        <span className="mt-1 block text-xs text-accent group-hover:underline">The ones you haven&rsquo;t played →</span>
      </span>
    </Link>
  )
}
