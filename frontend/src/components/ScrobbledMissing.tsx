import { errorMessage } from '../api/client'
import { useScrobbledMissing } from '../api/stats'
import { formatCount } from '../format'
import { OutsideArtist } from './QuickMenu'
import { Notice, Spinner } from './ui'

/**
 * Scrobbled, not in your library: the artists you've listened to most (Plex plays and
 * imported Last.fm and ListenBrainz scrobbles) that the library doesn't have, each with the
 * menu for an artist who isn't in it (Add to Lidarr…, Last.fm, gigs). `rows`: as many as fit.
 */
export function ScrobbledMissing({ serverId, rows = 10 }: { serverId: number; rows?: number }) {
  const found = useScrobbledMissing(serverId)
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const artists = found.data.slice(0, rows)
  if (!artists.length) return <p className="text-sm text-muted">Everyone you&rsquo;ve listened to is in your library.</p>
  return (
    <ol className="space-y-1" aria-label="Scrobbled, not in your library">
      {artists.map((a, i) => (
        <li key={a.name} className="flex items-center gap-3 text-sm">
          <span className="w-5 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}</span>
          <OutsideArtist serverId={serverId} name={a.name} className="min-w-0 flex-1 truncate rounded px-1 py-1 text-left font-medium hover:bg-surface-2" />
          <span className="shrink-0 text-xs text-muted tabular-nums">{formatCount(a.listens)} {a.listens === 1 ? 'listen' : 'listens'}</span>
        </li>
      ))}
    </ol>
  )
}
