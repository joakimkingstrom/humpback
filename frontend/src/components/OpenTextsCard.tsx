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
      help={`What Wikipedia, Last.fm, Discogs and CritiqueBrainz have written about an artist or album takes several requests to look up. Servers pass on the texts they looked up themselves, and one is used here only when servers on ${formatCount(now.needed)} unrelated networks, each with standing here, give the very same text of the same revision of the page. A few an hour are then looked up here too, to see that they were right, from the sources this server asks itself. How CritiqueBrainz and Discogs rate an album goes the same way, used when those servers' ratings are close.`}
      className={className}
    >
      <div className="space-y-3 text-sm">
        <p>
          {now.taken > 0
            ? `${formatCount(now.taken)} ${now.taken === 1 ? 'text here is' : 'texts here are'} from other servers and not yet looked up here.`
            : 'No text here is from other servers alone.'}{' '}
          {now.listed > 0 &&
            `Other servers list texts for ${formatCount(now.listed)} of the ${formatCount(now.wanted)} artists and albums here that this server hasn't looked up.`}{' '}
          {(now.ratings ?? 0) > 0 &&
            `${formatCount(now.ratings ?? 0)} of the albums' ratings ${now.ratings === 1 ? 'is' : 'are'} from other servers.`}
        </p>
        <SwitchRow
          className="border-t border-border pt-3"
          label="Take the texts and ratings other servers give"
          help="Their lists are asked a bucket at a time, which says nothing of what this library holds. Asking for a text names the artist or album. A text or rating this server has of its own is never replaced."
          on={now.take}
          onChange={(on) => set.mutate({ take: on })}
          disabled={set.isPending}
        />
        <SwitchRow
          label="Give the texts and ratings this server looked up"
          help="From Wikipedia, Last.fm, Discogs and CritiqueBrainz, with the page each is from and its licence. And the ratings from CritiqueBrainz and Discogs. Never a text taken from another server, one brought over from Plex or one written here."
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
