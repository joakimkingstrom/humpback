import { useSetlistFmKey, useSetSetlistFmKey } from '../api/gigs'
import { ServiceKeyCard } from './ServiceKeyCard'

/** The instance's setlist.fm API key (admins), for importing the gigs people went to. */
export function SetlistFmKeyCard() {
  return (
    <ServiceKeyCard
      title="setlist.fm API key"
      id="setlistfm"
      service="setlist.fm"
      env="SETLISTFM_API_KEY"
      field="API key"
      valid={/^[A-Za-z0-9-]{20,64}$/}
      query={useSetlistFmKey(true)}
      save={useSetSetlistFmKey()}
    >
      Lets people import gigs they marked as attended on setlist.fm (Settings → Import &amp; Export → Gigs). Apply for a free,
      non-commercial key at{' '}
      <a href="https://www.setlist.fm/settings/api" target="_blank" rel="noreferrer" className="text-accent underline">
        setlist.fm/settings/api
      </a>
      .
    </ServiceKeyCard>
  )
}
