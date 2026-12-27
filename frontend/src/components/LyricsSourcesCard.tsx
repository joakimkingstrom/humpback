import { errorMessage } from '../api/client'
import { useServices, useSetService, type ServiceId } from '../api/services'
import { ServiceUse } from './ServiceUse'
import { SwitchRow } from './Switch'
import { Card, Notice, Spinner } from './ui'

const SOURCES: { id: ServiceId; label: string; help: string }[] = [
  {
    id: 'lrclib',
    label: 'LRCLIB',
    help: 'Free, open lyrics, many timed to the music. Used by Library → Lyrics, and for new music when it looks up lyrics. When off, it’s asked nothing.',
  },
  {
    id: 'listenbrainz',
    label: 'ListenBrainz',
    help: 'How many people listen to each track, for tracks without a popularity of their own. It’s sent your artists’ MusicBrainz IDs, and nothing about you. When off, it’s asked nothing, and the numbers it gave stay. Scrobbling to ListenBrainz isn’t affected.',
  },
]

/** Settings → Services → Music (admins): the sources that need no key, on or off: LRCLIB
 * for lyrics, and ListenBrainz for popularity. */
export function LyricsSourcesCard() {
  const services = useServices()
  const set = useSetService()
  return (
    <Card help="These need no key, so they’re on unless turned off here." title="Default sources">
      <div className="space-y-3">
        {services.isPending ? (
          <Spinner small />
        ) : services.isError ? (
          <Notice tone="error">{errorMessage(services.error)}</Notice>
        ) : (
          SOURCES.map(({ id, label, help }) => (
            <SwitchRow
              key={id}
              label={label}
              help={help}
              note={<ServiceUse service={id} />}
              on={
                set.isPending && set.variables.id === id ? set.variables.enabled : (services.data.find((s) => s.id === id)?.enabled ?? true)
              }
              disabled={set.isPending}
              onChange={(enabled) => set.mutate({ id, enabled })}
              className="text-sm"
            />
          ))
        )}
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
