import { errorMessage } from '../api/client'
import { useOpenNetwork, useOpenTexts, useSetOpenTexts } from '../api/federation'
import { formatCount } from '../format'
import { SwitchRow } from './Switch'
import { Card, Notice, Spinner } from './ui'

/**
 * What's written about artists and albums, over humpback.network. A text is taken only where
 * several servers with standing here give the very same one, and a few are then held up against
 * the source. How many, and whether this server gives its own and takes others'. Shown while
 * this server takes part.
 */
export function OpenTextsCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenTexts(open.data?.on === true)
  const set = useSetOpenTexts()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card
      title="Biographies, reviews and ratings"
      help={`Looking up what Wikipedia, Last.fm, Discogs, and CritiqueBrainz have written about an artist or album takes several requests. Servers share the texts they looked up themselves, and one is only used here when trusted servers on ${formatCount(now.needed)} unrelated networks share exactly the same text from the same page revision. A few per hour are then checked against the sources. CritiqueBrainz and Discogs album ratings work the same way, used when the servers' ratings are close.`}
      className={className}
    >
      <div className="space-y-3 text-sm">
        <p>
          {now.taken > 0
            ? `${formatCount(now.taken)} ${now.taken === 1 ? 'text here is' : 'texts here are'} from other servers, not yet checked here.`
            : 'No texts here come only from other servers.'}{' '}
          {now.listed > 0 &&
            `Other servers list texts for ${formatCount(now.listed)} of the ${formatCount(now.wanted)} artists and albums here that haven't been looked up.`}{' '}
          {(now.ratings ?? 0) > 0 &&
            `${formatCount(now.ratings ?? 0)} album ${now.ratings === 1 ? 'rating is' : 'ratings are'} from other servers.`}
        </p>
        <SwitchRow
          className="border-t border-border pt-3"
          label="Request texts and ratings from other servers"
          help="Lists are requested in batches, so they reveal nothing about what this library holds. Requesting a text names the artist or album. Texts and ratings this server already has are never replaced."
          on={now.take}
          onChange={(on) => set.mutate({ take: on })}
          disabled={set.isPending}
        />
        <SwitchRow
          label="Share the texts and ratings looked up here"
          help="From Wikipedia, Last.fm, Discogs, and CritiqueBrainz, with each one's source page and licence, plus CritiqueBrainz and Discogs ratings. Never texts from other servers, imported from Plex, or written here."
          note={`${formatCount(now.given)} so far`}
          on={now.give}
          onChange={(on) => set.mutate({ give: on })}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
