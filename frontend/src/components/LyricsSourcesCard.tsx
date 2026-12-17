import { errorMessage } from '../api/client'
import { useServices, useSetService } from '../api/services'
import { ServiceUse } from './ServiceUse'
import { SwitchRow } from './Switch'
import { Card, Notice, Spinner } from './ui'

/** Settings → Services → Music (admins): the sources that need no key, on or off: LRCLIB,
 * for lyrics. */
export function LyricsSourcesCard() {
  const services = useServices()
  const set = useSetService()
  const lrclib = services.data?.find((s) => s.id === 'lrclib')
  const on = set.isPending && set.variables.id === 'lrclib' ? set.variables.enabled : (lrclib?.enabled ?? true)
  return (
    <Card help="These need no key, so they’re on unless turned off here." title="Default sources">
      <div className="space-y-3">
        {services.isPending ? (
          <Spinner small />
        ) : services.isError ? (
          <Notice tone="error">{errorMessage(services.error)}</Notice>
        ) : (
          <SwitchRow
            label="LRCLIB"
            help="Free, open lyrics, many timed to the music. Used by Library → Lyrics, and for new music when it looks up lyrics. When off, it’s asked nothing."
            note={<ServiceUse service="lrclib" />}
            on={on}
            disabled={set.isPending}
            onChange={(enabled) => set.mutate({ id: 'lrclib', enabled })}
            className="text-sm"
          />
        )}
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
