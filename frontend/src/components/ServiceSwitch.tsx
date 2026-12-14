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
          ? `${name} is on. When off, it isn’t used, and the settings here are kept.`
          : `${name} is off and isn’t used. The settings here are kept.`
      }
    >
      <span className="inline-flex">
        <Switch on={service.enabled} label={`Use ${name}`} disabled={set.isPending} onChange={(enabled) => set.mutate({ id, enabled })} />
      </span>
    </Tooltip>
  )
}

/** A source a page of Settings → Services can have: `card` is where it's set up. Whether it
 * is comes from Settings → Services' list of services, or (`configured`) from its own
 * settings, for a source that isn't on that list. */
export type Source = { id: string; name: string; about: string; card: ReactNode; configured?: boolean }

/**
 * A Services page's sources: the ones set up (or added) each with its card, on the left;
 * beside them what's always there (`fixed`: the sources that need no key), "Add new source",
 * which lists the rest, and `below` it what goes under that. A source is added by picking it
 * there: its card appears, to be filled in, and stays while the page is open. With none set
 * up, what's on the right moves left, unless there's something `below`: then the left is
 * left empty.
 */
export function Sources({ sources, fixed, below, what }: { sources: Source[]; fixed?: ReactNode; below?: ReactNode; what: string }) {
  const services = useServices()
  const [added, setAdded] = useState<string[]>([])
  // (Shown once, kept: a card doesn't vanish while what it sets is being changed.)
  const [kept] = useState(() => new Set<string>())
  if (services.isPending) return <Spinner />
  const configured = (s: Source) => s.configured ?? Boolean(services.data?.find((x) => x.id === s.id)?.configured)
  const has = (s: Source) => added.includes(s.id) || kept.has(s.id) || configured(s)
  const shown = sources.filter(has)
  for (const s of shown) kept.add(s.id)
  const rest = sources.filter((s) => !has(s))
  const add = (
    <Card help={`More sources ${what}. What each needs is explained on its card.`} title="Add new source">
      {rest.length === 0 && <p className="text-sm text-muted">Every available source has been added.</p>}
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
  if (shown.length === 0 && !below) return fixed ? <Columns left={fixed} right={add} /> : <Columns left={add} right={null} />
  return (
    <Columns
      // (Something there, for the right to stay right: only on a wide screen, where there are two.)
      left={shown.length > 0 ? cards : <div aria-hidden className="hidden lg:block" />}
      right={
        <>
          {fixed}
          {add}
          {below}
        </>
      }
    />
  )
}
