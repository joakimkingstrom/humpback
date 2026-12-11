import { useId } from 'react'
import { errorMessage } from '../api/client'
import { useOpenNetwork, useSetSharedGigs, useSharedGigs } from '../api/federation'
import { formatCount } from '../format'
import { Switch } from './Switch'
import { Card, Notice, Spinner } from './ui'

/**
 * Gigs between servers, for the admin: how many this server gives out for its people, how many
 * it holds from servers with standing here, and the switch over everybody's own choices.
 * Shown while this server takes part in the open network.
 */
export function SharedGigsCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useSharedGigs(open.data?.on === true)
  const set = useSetSharedGigs()
  const label = useId()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card title="Gigs between servers" className={className}>
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          People here can add gigs and choose to share them (Gigs → Your gigs and sharing). A gig somebody typed in can’t be checked, so
          gigs are only shown from servers that have earned standing here, marked as shared by another server.
        </p>
        <p className="text-muted">
          {`${formatCount(now.given)} ${now.given === 1 ? 'gig goes' : 'gigs go'} out from here, chosen by ${formatCount(now.people)} ${now.people === 1 ? 'person' : 'people'} and gig by gig. `}
          {`${formatCount(now.held)} ${now.held === 1 ? 'gig' : 'gigs'} held from ${formatCount(now.servers)} ${now.servers === 1 ? 'server' : 'servers'} with standing here`}
          {now.waiting > 0
            ? `, and ${formatCount(now.waiting)} more ${now.waiting === 1 ? 'server’s' : 'servers’'} not shown until ${now.waiting === 1 ? 'it has' : 'they have'} earned it.`
            : '.'}
        </p>
        <div className="flex items-start gap-3 border-t border-border pt-3">
          <Switch on={now.on} onChange={(on) => set.mutate(on)} labelledBy={label} disabled={set.isPending} />
          <span>
            <span id={label} className="block font-medium">
              Give out the gigs people here share
            </span>
            <span className="block text-muted">
              Servers that meet this one are given them, signed by this server: who plays, when and where, never who shared it. Off, nothing
              goes out whatever each person has chosen. What each person shares is theirs to choose, gigs a gig service found among them;
              they’re told where its terms don’t allow passing listings on.
            </span>
          </span>
        </div>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
