import { useListenBrainzToken, useSetListenBrainzToken } from '../api/files'
import { ServiceKeyCard } from './ServiceKeyCard'

/** The token ListenBrainz is asked with for how popular tracks are (admins). Nobody's
 * scrobbling goes by it: that has each person's own. */
export function ListenBrainzTokenCard() {
  return (
    <ServiceKeyCard
      title="ListenBrainz user token"
      id="listenbrainz"
      service="ListenBrainz"
      env="LISTENBRAINZ_TOKEN"
      field="User token"
      valid={/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i}
      placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
      query={useListenBrainzToken()}
      save={useSetListenBrainzToken()}
    >
      How many people listen to each track, for tracks without a popularity of their own. It’s asked about your artists by their MusicBrainz
      IDs. Any account’s token works, and scrobbling isn’t affected. Find yours at{' '}
      <a href="https://listenbrainz.org/settings/" target="_blank" rel="noreferrer" className="text-accent underline">
        listenbrainz.org/settings
      </a>
      .
    </ServiceKeyCard>
  )
}
