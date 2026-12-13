import { useState } from 'react'
import { useMe } from '../api/hooks'
import { useLastFmStatus } from '../api/listens'
import {
  FileImportCard,
  LastFmImportCard,
  LibreFmImportCard,
  ListenBrainzImportCard,
  MalojaImportCard,
} from '../pages/ListeningSettingsPage'
import { LastFmKeyCard } from './LastFmKeyCard'
import { choiceTile } from './looks'

type Service = 'lastfm' | 'listenbrainz' | 'librefm' | 'maloja' | 'spotify' | 'applemusic'

const SERVICES: { id: Service; name: string; about: string }[] = [
  { id: 'lastfm', name: 'Last.fm', about: 'Your username, and an API key with Last.fm Pro' },
  { id: 'listenbrainz', name: 'ListenBrainz', about: 'Your username' },
  { id: 'librefm', name: 'Libre.fm', about: 'Your username' },
  { id: 'maloja', name: 'Maloja', about: 'Your server’s address' },
  { id: 'spotify', name: 'Spotify', about: 'The data Spotify sends you' },
  { id: 'applemusic', name: 'Apple Music', about: 'The data Apple sends you' },
]

/**
 * Importing scrobbles: first where from, then that one's import, with whatever it needs set
 * up beside it (Last.fm's API key, for an admin, when there's none). One import runs at a
 * time; each can be done again later for what's new. An import
 * carries on by itself: nothing waits for it.
 */
export function ScrobbleImports() {
  const [chosen, setChosen] = useState<Service | null>(null)
  const admin = Boolean(useMe().data?.is_admin)
  const lastfm = useLastFmStatus()
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3" role="radiogroup" aria-label="Where your scrobbles are">
        {SERVICES.map((s) => (
          <button
            key={s.id}
            type="button"
            role="radio"
            aria-checked={chosen === s.id}
            onClick={() => setChosen(s.id)}
            className={choiceTile(chosen === s.id)}
          >
            <span className="block font-medium">{s.name}</span>
            <span className="block text-xs text-muted">{s.about}</span>
          </button>
        ))}
      </div>
      {chosen === 'lastfm' && (
        <div className="space-y-4">
          {admin && lastfm.data && !lastfm.data.available && <LastFmKeyCard />}
          <LastFmImportCard isAdmin={admin} />
        </div>
      )}
      {chosen === 'listenbrainz' && <ListenBrainzImportCard />}
      {chosen === 'librefm' && <LibreFmImportCard />}
      {chosen === 'maloja' && <MalojaImportCard />}
      {(chosen === 'spotify' || chosen === 'applemusic') && <FileImportCard key={chosen} source={chosen} />}
    </div>
  )
}
