import { useSetTicketmasterKey, useTicketmasterKey } from '../api/live'
import { ServiceKeyCard } from './ServiceKeyCard'

/** The instance's Ticketmaster key (admins), upcoming gigs' second source, and today's requests. */
export function TicketmasterKeyCard() {
  const key = useTicketmasterKey(true)
  return (
    <ServiceKeyCard
      title="Ticketmaster API key"
      id="ticketmaster"
      service="Ticketmaster"
      env="TICKETMASTER_API_KEY"
      field="Consumer Key"
      valid={/^[A-Za-z0-9]{16,64}$/}
      placeholder="Letters and digits"
      query={key}
      save={useSetTicketmasterKey()}
      status={
        <p className="text-muted">
          Today: {key.data?.calls} of {key.data?.cap} requests.
        </p>
      }
    >
      A second source for Gigs → Upcoming: all gigs near each person are fetched and matched against their artists. Create a free app at{' '}
      <a href="https://developer.ticketmaster.com" target="_blank" rel="noreferrer" className="text-accent underline">
        developer.ticketmaster.com
      </a>{' '}
      and paste its Consumer Key (5,000 requests per day).
    </ServiceKeyCard>
  )
}
