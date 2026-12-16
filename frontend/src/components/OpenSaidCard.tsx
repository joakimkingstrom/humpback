import { errorMessage } from '../api/client'
import { useOpenNetwork, useOpenSaid, useSetOpenSaid } from '../api/federation'
import { formatCount } from '../format'
import { SwitchRow } from './Switch'
import { Card, Notice, Spinner } from './ui'

/**
 * Similar artists, styles, and moods over humpback.network. No source can be asked about these,
 * so a name is used only where several servers with standing here say it. What was filled in
 * from that, and whether this server says what it has and takes what others say. Shown while
 * this server takes part.
 */
export function OpenSaidCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenSaid(open.data?.on === true)
  const set = useSetOpenSaid()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const filled = now.filled
  const popular = filled.popularity ?? 0
  const any = (filled.similar ?? 0) + (filled.styles ?? 0) + (filled.moods ?? 0) + popular > 0
  return (
    <Card
      title="Similar artists, styles, and moods"
      help={`Similar artists, styles, and moods can’t be looked up anywhere, so servers share what they have. A name is used here only when trusted servers on ${formatCount(now.needed)} unrelated networks agree. For track popularity, the median of similar numbers is used. Only what has none of its own is filled in.`}
      className={className}
    >
      <div className="space-y-3 text-sm">
        <p>
          {any
            ? `Filled in from what servers agree on: similar artists for ${formatCount(filled.similar ?? 0)}, styles for ${formatCount(filled.styles ?? 0)}, moods for ${formatCount(filled.moods ?? 0)}, popularity for ${formatCount(popular)} ${popular === 1 ? 'track' : 'tracks'}.`
            : 'Nothing has been filled in from what servers agree on yet.'}{' '}
          {now.said > 0 && `Other servers have shared data on ${formatCount(now.said)} of this library’s artists and albums.`}
        </p>
        <SwitchRow
          className="border-t border-border pt-3"
          label="Request what other servers share"
          help="Requested in batches, so the request reveals nothing about what this library holds. What Plex or a person set on an artist or album is never changed."
          on={now.take}
          onChange={(on) => set.mutate({ take: on })}
          disabled={set.isPending}
        />
        <SwitchRow
          label="Share what this server has"
          help="Similar artists, styles, moods, and track popularity, by MusicBrainz ID. Only what came with the library, never what other servers filled in."
          note={`${formatCount(now.given)} ${now.given === 1 ? 'artist or album has' : 'artists and albums have'} something to share`}
          on={now.give}
          onChange={(on) => set.mutate({ give: on })}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
