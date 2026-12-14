import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useId } from 'react'
import { api, errorMessage, unwrap, type Schemas } from '../api/client'
import { Switch } from './Switch'
import { Tooltip } from './Tooltip'
import { Button, Card, Notice, Spinner, Help } from './ui'
import { ServiceUse } from './ServiceUse'

type AboutSources = Schemas['AboutSourcesSettings']

const KEY = ['admin', 'about-sources'] as const

const PLACES: Record<string, { name: string; about: string }> = {
  nfo: { name: 'The music folder', about: 'The biography in an artist.nfo and the review in an album.nfo, next to the music.' },
  wikipedia: { name: 'Wikipedia', about: 'The introduction of the English article, for artists and albums.' },
  lastfm: { name: 'Last.fm', about: 'Last.fm biographies and album wikis. Needs the Last.fm API key (Services → Other).' },
  critiquebrainz: { name: 'CritiqueBrainz', about: 'An album’s most popular review. Many are from the BBC.' },
  discogs: { name: 'Discogs', about: 'The artist’s profile.' },
}

function Arrow({ up }: { up: boolean }) {
  return (
    <svg viewBox="0 0 16 16" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true">
      <path d={up ? 'M3.5 10 8 5.5 12.5 10' : 'M3.5 6 8 10.5 12.5 6'} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

/** Settings → Services → Music (admins): where biographies and reviews come from. The first
 * place in the list that has a text is the one shown; a place that's off isn't asked. */
export function AboutSourcesCard() {
  const qc = useQueryClient()
  const id = useId()
  const current = useQuery({ queryKey: KEY, queryFn: () => unwrap(api.GET('/api/admin/about-sources')) })
  const save = useMutation({
    mutationFn: (body: AboutSources) => unwrap(api.PUT('/api/admin/about-sources', { body })),
    onSuccess: (data) => qc.setQueryData(KEY, data),
  })
  const shown = save.isPending ? save.variables : current.data
  const move = (place: string, by: number) => {
    if (!shown) return
    const order = [...shown.order]
    const at = order.indexOf(place)
    const to = at + by
    if (at < 0 || to < 0 || to >= order.length) return
    order.splice(to, 0, ...order.splice(at, 1))
    save.mutate({ ...shown, order })
  }
  const turn = (place: string, on: boolean) => {
    if (!shown) return
    const off = new Set(shown.off ?? [])
    if (on) off.delete(place)
    else off.add(place)
    save.mutate({ ...shown, off: [...off] })
  }
  return (
    <Card
      help="Where text about an artist or album comes from, when the library has none of its own. The first source in this list with a text is used, and its name is shown beside it. Sources that are off aren’t used."
      title="Biographies and reviews"
    >
      <div className="space-y-3">
        {current.isPending ? (
          <Spinner small />
        ) : current.isError ? (
          <Notice tone="error">{errorMessage(current.error)}</Notice>
        ) : (
          <ol className="space-y-2">
            {(shown?.order ?? []).map((place, at, all) => {
              const about = PLACES[place] ?? { name: place, about: '' }
              const on = !(shown?.off ?? []).includes(place)
              return (
                <li key={place} className="flex items-start gap-3 text-sm">
                  <span className="flex shrink-0 gap-1">
                    <Tooltip content="Earlier">
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`${about.name}: earlier`}
                        disabled={at === 0}
                        onClick={() => move(place, -1)}
                      >
                        <Arrow up />
                      </Button>
                    </Tooltip>
                    <Tooltip content="Later">
                      <Button
                        size="sm"
                        variant="ghost"
                        aria-label={`${about.name}: later`}
                        disabled={at === all.length - 1}
                        onClick={() => move(place, 1)}
                      >
                        <Arrow up={false} />
                      </Button>
                    </Tooltip>
                  </span>
                  <span className="min-w-0 flex-1" id={`${id}-${place}`}>
                    <span className="font-medium">
                      <Help text={about.about}>{about.name}</Help>
                    </span>
                    {place === 'lastfm' && !current.data.lastfm_key && (
                      <span className="block text-muted">No key is set, so this source isn’t used.</span>
                    )}
                    {place !== 'nfo' && <ServiceUse service={place} />}
                  </span>
                  <Switch on={on} onChange={(next) => turn(place, next)} labelledBy={`${id}-${place}`} />
                </li>
              )
            })}
          </ol>
        )}
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
      </div>
    </Card>
  )
}
