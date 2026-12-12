import { useId } from 'react'
import { errorMessage } from '../api/client'
import { useOpenNetwork, useOpenSaid, useSetOpenSaid } from '../api/federation'
import { formatCount } from '../format'
import { Switch } from './Switch'
import { Card, Notice, Spinner } from './ui'

/**
 * Similar artists, styles and moods over the open network. No source can be asked about these,
 * so a name is used only where several servers with standing here say it. What was filled in
 * from that, and whether this server says what it has and takes what others say. Shown while
 * this server takes part.
 */
export function OpenSaidCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenSaid(open.data?.on === true)
  const set = useSetOpenSaid()
  const give = useId()
  const take = useId()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const filled = now.filled
  const popular = filled.popularity ?? 0
  const any = (filled.similar ?? 0) + (filled.styles ?? 0) + (filled.moods ?? 0) + popular > 0
  return (
    <Card title="Similar artists, styles and moods" className={className}>
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Which artists are like an artist, and the styles and moods of artists and albums, have no source to look them up at. Servers say
          what they have, and a name is used here only when servers on {formatCount(now.needed)} unrelated networks, each with standing
          here, say it. How popular a track is goes the same way: a number is used when they say about the same, and it’s the middle one.
          Only artists, albums and tracks that have none of their own are filled in.
        </p>
        <p>
          {any
            ? `Filled in from what servers agree on: similar artists for ${formatCount(filled.similar ?? 0)}, styles for ${formatCount(filled.styles ?? 0)}, moods for ${formatCount(filled.moods ?? 0)}, popularity for ${formatCount(popular)} ${popular === 1 ? 'track' : 'tracks'}.`
            : 'Nothing has been filled in from what servers agree on yet.'}{' '}
          {now.said > 0 && `Other servers have said something about ${formatCount(now.said)} of this library’s artists and albums.`}
        </p>
        <div className="flex items-start gap-3 border-t border-border pt-3">
          <Switch on={now.take} onChange={(on) => set.mutate({ take: on })} labelledBy={take} disabled={set.isPending} />
          <span>
            <span id={take} className="block font-medium">
              Take what other servers say
            </span>
            <span className="block text-muted">
              Asked a bucket at a time, so nothing in the question says what this library holds. What Plex or a person put on an artist or
              album is never changed.
            </span>
          </span>
        </div>
        <div className="flex items-start gap-3">
          <Switch on={now.give} onChange={(on) => set.mutate({ give: on })} labelledBy={give} disabled={set.isPending} />
          <span>
            <span id={give} className="block font-medium">
              Say what this server has
            </span>
            <span className="block text-muted">
              {`The similar artists, styles and moods of ${formatCount(now.given)} artists and albums here, and how popular its tracks are, by their MusicBrainz IDs: what came with the library, never what was filled in from other servers.`}
            </span>
          </span>
        </div>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
