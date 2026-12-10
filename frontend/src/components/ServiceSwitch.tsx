import { useState, type ReactNode } from 'react'
import { useServices, useSetService, type ServiceId } from '../api/services'
import { Switch } from './Switch'
import { Tooltip } from './Tooltip'
import { Button, Card, Columns, Spinner } from './ui'

/** A service's on/off switch, for the corner of its card (admins): off, what's set for it is
 * kept and nothing uses it. Nothing until something's set. */
export function ServiceSwitch({ id, name }: { id: ServiceId; name: string }) {
  const service = useServices().data?.find((s) => s.id === id)
  const set = useSetService()
  if (!service?.configured) return null
  return (
    <Tooltip
      content={
        service.enabled
          ? `${name} is on. Off: nothing uses it, and what’s set here is kept.`
          : `${name} is off: nothing uses it. What’s set here is kept.`
      }
    >
      <span className="inline-flex">
        <Switch on={service.enabled} label={`Use ${name}`} disabled={set.isPending} onChange={(enabled) => set.mutate({ id, enabled })} />
      </span>
    </Tooltip>
  )
}

/** A source a page of Settings → Services can have: `card` is where it's set up. */
export type Source = { id: ServiceId; name: string; about: string; card: ReactNode }

/**
 * A Services page's sources: the ones set up (or just added) each with its card, on the left;
 * beside them what's always there (`fixed`: the sources that need no key) and "Add new
 * source", which lists the rest. A source is added by picking it there: its card appears,
 * to be filled in. With none set up, what's on the right moves left.
 */
export function Sources({ sources, fixed, what }: { sources: Source[]; fixed?: ReactNode; what: string }) {
  const services = useServices()
  const [added, setAdded] = useState<ServiceId[]>([])
  if (services.isPending) return <Spinner />
  const has = (s: Source) => added.includes(s.id) || Boolean(services.data?.find((x) => x.id === s.id)?.configured)
  const shown = sources.filter(has)
  const rest = sources.filter((s) => !has(s))
  const add = (
    <Card title="Add new source">
      <p className="mb-3 text-sm text-muted">More places {what}. Each needs a key or an app of your own, which its card explains.</p>
      {rest.length === 0 && <p className="text-sm text-muted">Every source there is has been added.</p>}
      <ul className="divide-y divide-border">
        {rest.map((s) => (
          <li key={s.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
            <span className="min-w-0">
              <span className="block font-medium">{s.name}</span>
              <span className="block text-muted">{s.about}</span>
            </span>
            <Button size="sm" onClick={() => setAdded([...added, s.id])} aria-label={`Add ${s.name}`}>
              Add
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  )
  const cards = shown.map((s) => <div key={s.id}>{s.card}</div>)
  if (shown.length === 0) return fixed ? <Columns left={fixed} right={add} /> : <Columns left={add} right={null} />
  return (
    <Columns
      left={cards}
      right={
        <>
          {fixed}
          {add}
        </>
      }
    />
  )
}
