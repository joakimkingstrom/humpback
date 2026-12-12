import { useId } from 'react'
import { errorMessage } from '../api/client'
import { useOpenNetwork, useOpenTexts, useSetOpenTexts } from '../api/federation'
import { formatCount } from '../format'
import { Switch } from './Switch'
import { Card, Notice, Spinner } from './ui'

/**
 * What's written about artists and albums, over the open network. A text is taken only where
 * several servers with standing here give the very same one, and a few are then held up against
 * the source. How many, and whether this server gives its own and takes others'. Shown while
 * this server takes part.
 */
export function OpenTextsCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenTexts(open.data?.on === true)
  const set = useSetOpenTexts()
  const give = useId()
  const take = useId()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card title="Biographies and reviews" className={className}>
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          What Wikipedia has written about an artist or album takes several requests to look up. Servers pass on the texts they looked up
          themselves, and one is used here only when servers on {formatCount(now.needed)} unrelated networks, each with standing here, give
          the very same text of the same revision of the page. A few an hour are then looked up here too, to see that they were right.
        </p>
        <p>
          {now.taken > 0
            ? `${formatCount(now.taken)} ${now.taken === 1 ? 'text here is' : 'texts here are'} from other servers and not yet looked up here.`
            : 'No text here is from other servers alone.'}{' '}
          {now.listed > 0 &&
            `Other servers list texts for ${formatCount(now.listed)} of the ${formatCount(now.wanted)} artists and albums here that this server hasn't looked up.`}
        </p>
        <div className="flex items-start gap-3 border-t border-border pt-3">
          <Switch on={now.take} onChange={(on) => set.mutate({ take: on })} labelledBy={take} disabled={set.isPending} />
          <span>
            <span id={take} className="block font-medium">
              Take texts other servers give
            </span>
            <span className="block text-muted">
              Their lists are asked a bucket at a time, which says nothing of what this library holds. Asking for a text names the artist or
              album. A text this library has of its own is never replaced.
            </span>
          </span>
        </div>
        <div className="flex items-start gap-3">
          <Switch on={now.give} onChange={(on) => set.mutate({ give: on })} labelledBy={give} disabled={set.isPending} />
          <span>
            <span id={give} className="block font-medium">
              Give the texts this server looked up
            </span>
            <span className="block text-muted">
              {`${formatCount(now.given)} so far, from Wikipedia (CC BY-SA), with the page each is from. Never a text taken from another server, one brought over from Plex or one written here.`}
            </span>
          </span>
        </div>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
