import { errorMessage } from '../api/client'
import { useOpenNetwork, useSetSharedGigs, useSharedGigs } from '../api/federation'
import { formatCount } from '../format'
import { SwitchRow } from './Switch'
import { Card, Notice, Spinner } from './ui'

/**
 * Gigs between servers, for the admin: how many this server gives out for its people, how many
 * it holds from servers with standing here, and the switch over everybody's own choices.
 * Shown while this server takes part in humpback.network.
 */
export function SharedGigsCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useSharedGigs(open.data?.on === true)
  const set = useSetSharedGigs()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card
      title="Gigs"
      help="People here can add gigs and share them (Gigs → Your gigs and sharing). Gigs typed in by people can’t be checked, so only gigs from trusted servers are shown, marked as shared by another server."
      className={className}
    >
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          {`${formatCount(now.given)} ${now.given === 1 ? 'gig is' : 'gigs are'} shared from here, chosen gig by gig by ${formatCount(now.people)} ${now.people === 1 ? 'person' : 'people'}. `}
          {`${formatCount(now.held)} ${now.held === 1 ? 'gig' : 'gigs'} from ${formatCount(now.servers)} trusted ${now.servers === 1 ? 'server' : 'servers'}`}
          {now.waiting > 0
            ? `, and ${formatCount(now.waiting)} more ${now.waiting === 1 ? 'server’s' : 'servers’'} not shown until ${now.waiting === 1 ? 'it has' : 'they have'} earned trust.`
            : '.'}
        </p>
        <SwitchRow
          className="border-t border-border pt-3"
          label="Share gigs with other servers"
          help="Servers that contact this one receive them, signed by this server: who’s playing, when, and where, never who shared them. When off, nothing is shared, whatever each person has chosen. Each person chooses what to share, including gigs found by a gig service; they’re told when its terms don’t allow passing listings on."
          on={now.on}
          onChange={(on) => set.mutate(on)}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
