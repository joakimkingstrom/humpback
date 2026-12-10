import { useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import {
  useDecideSuggestions,
  useMetadataSuggestions,
  useSuggestionGroups,
  type MetadataSuggestion,
  type SuggestionGroup,
} from '../api/metadata'
import { formatCount } from '../format'
import { countryName } from '../places'
import { useConfirm } from './Confirm'
import { iconButton } from './looks'
import { Tooltip } from './Tooltip'
import { Badge, Button, Card, Notice, Spinner } from './ui'

const FIELDS: Record<string, string> = {
  genres: 'Genres',
  dates: 'Release dates',
  labels: 'Labels',
  release_types: 'Release types',
  original_artists: 'Original artist',
  countries: 'Countries',
  band_members: 'Band members',
  identity: 'Titles',
}

type Change = SuggestionGroup['change']

/** The kinds of change, the ones that ask least first. */
const CHANGES: { id: Change; title: string; about: string }[] = [
  { id: 'adds', title: 'Fills in a blank', about: 'There’s nothing there now. Nothing of yours is changed.' },
  { id: 'more', title: 'Adds detail', about: 'What you have stays, with more beside it: the day of a year, genres beside yours.' },
  { id: 'changes', title: 'Changes what’s there', about: 'Something of yours would be replaced. Worth a look.' },
]

function TickIcon() {
  return (
    <svg
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className="size-4"
    >
      <path d="m3 8.5 3.5 3.5L13 4.5" />
    </svg>
  )
}

function CrossIcon() {
  return (
    <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden className="size-4">
      <path d="m4 4 8 8M12 4l-8 8" />
    </svg>
  )
}

type Titles = { title?: string | null; tracks?: [number, number, string][] }

/** A suggestion's value on one line: what it is now, or what's offered. */
function brief(field: string, value: Record<string, unknown>): string {
  if (field === 'genres') return ((value.genres as string[] | undefined) ?? []).join(', ') || 'none'
  if (field === 'dates') return (value.date as string | null) ?? 'none'
  if (field === 'labels') return (value.label as string | null) ?? 'none'
  if (field === 'release_types') return (value.type as string | null) ?? 'none'
  if (field === 'original_artists') return (value.artist as string | null) ?? 'none'
  if (field === 'countries') return value.code ? countryName(String(value.code)) : 'not known'
  if (field === 'band_members') {
    const members = (value.members as { name: string }[] | undefined) ?? []
    return members.length ? members.map((m) => m.name).join(', ') : 'not known'
  }
  const titles = value as Titles
  const tracks = (titles.tracks ?? []).map(([disc, number, title]) => `${disc}.${number} ${title}`)
  return [titles.title, ...tracks].filter(Boolean).join(' · ')
}

const nameOf = (item: MetadataSuggestion) => (item.artist ? `${item.artist} · ${item.title}` : item.title)

/** One suggestion on a line: what it's about and what would happen. */
function Line({ item, children }: { item: MetadataSuggestion; children?: ReactNode }) {
  return (
    <li className="flex items-start gap-3 py-1">
      <span className="min-w-0 flex-1 gap-x-4 sm:grid sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <span className="font-medium">{nameOf(item)}</span>
        <span className="block break-words text-muted">
          {item.change !== 'adds' && (
            <>
              <span className="line-through decoration-muted/60">{brief(item.field, item.was)}</span>
              <span aria-hidden> → </span>
              <span className="sr-only"> becomes </span>
            </>
          )}
          <span className="text-text">{brief(item.field, item.value)}</span>
        </span>
      </span>
      {children}
    </li>
  )
}

const PAGE = 25

/** A group's suggestions, each to accept or refuse by itself. */
function Each({ group }: { group: SuggestionGroup }) {
  const [shown, setShown] = useState(PAGE)
  const found = useMetadataSuggestions({ field: group.field, change: group.change, peer: group.peer }, shown)
  const decide = useDecideSuggestions()
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  return (
    <>
      <ul className="divide-y divide-border">
        {found.data.items.map((item) => (
          <Line key={item.id} item={item}>
            <span className="flex shrink-0 gap-1">
              <Tooltip content="Accept">
                <button
                  type="button"
                  aria-label={`Accept: ${nameOf(item)}, ${FIELDS[item.field] ?? item.field}`}
                  disabled={decide.isPending}
                  onClick={() => decide.mutate({ accept: true, ids: [item.id] })}
                  className={iconButton}
                >
                  <TickIcon />
                </button>
              </Tooltip>
              <Tooltip content="Refuse">
                <button
                  type="button"
                  aria-label={`Refuse: ${nameOf(item)}, ${FIELDS[item.field] ?? item.field}`}
                  disabled={decide.isPending}
                  onClick={() => decide.mutate({ accept: false, ids: [item.id] })}
                  className={iconButton}
                >
                  <CrossIcon />
                </button>
              </Tooltip>
            </span>
          </Line>
        ))}
      </ul>
      {found.data.total > found.data.items.length && (
        <Button size="sm" variant="ghost" busy={found.isFetching} onClick={() => setShown(shown + PAGE)}>
          Show more
        </Button>
      )}
      {decide.isError && <Notice tone="error">{errorMessage(decide.error)}</Notice>}
    </>
  )
}

/** Suggestions that can be decided as one: how many, a few of them, and the whole group's
 * accept and refuse. Opened, each can be decided by itself. */
function Group({ group }: { group: SuggestionGroup }) {
  const decide = useDecideSuggestions()
  const [ask, asking] = useConfirm()
  const [open, setOpen] = useState(false)
  const field = FIELDS[group.field] ?? group.field
  const from = group.by ?? 'MusicBrainz'
  const name = `${field} from ${from}`
  const all = (accept: boolean) => {
    const then = () => decide.mutate({ accept, field: group.field, change: group.change, peer: group.peer })
    if (group.count === 1) return then()
    ask({
      title: `${accept ? 'Accept' : 'Refuse'} all ${formatCount(group.count)}: ${name.toLowerCase().replace('musicbrainz', 'MusicBrainz')}?`,
      body: accept
        ? 'They’re applied now, and after every scan from then on. Your music files aren’t changed.'
        : 'They aren’t offered again, unless what’s suggested changes.',
      yes: accept ? 'Accept all' : 'Refuse all',
      then,
    })
  }
  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-2 font-medium">
          {field}
          <Badge>{from}</Badge>
          <span className="font-normal tabular-nums text-muted">{formatCount(group.count)}</span>
        </span>
        <Button size="sm" busy={decide.isPending} aria-label={`Accept all: ${name}`} onClick={() => all(true)}>
          Accept all
        </Button>
        <Button size="sm" variant="ghost" disabled={decide.isPending} aria-label={`Refuse all: ${name}`} onClick={() => all(false)}>
          Refuse all
        </Button>
      </div>
      {open ? (
        <Each group={group} />
      ) : (
        <ul>
          {group.examples.map((item) => (
            <Line key={item.id} item={item} />
          ))}
        </ul>
      )}
      {(open || group.count > group.examples.length) && (
        <Button
          size="sm"
          variant="ghost"
          aria-expanded={open}
          aria-label={`${open ? 'Close' : 'Look through'}: ${name}`}
          onClick={() => setOpen(!open)}
        >
          {open ? 'Close' : `Look through all ${formatCount(group.count)}`}
        </Button>
      )}
      {!open && group.count <= group.examples.length && group.count > 1 && (
        <Button size="sm" variant="ghost" aria-expanded={open} aria-label={`Decide one by one: ${name}`} onClick={() => setOpen(true)}>
          Decide one by one
        </Button>
      )}
      {decide.isError && <Notice tone="error">{errorMessage(decide.error)}</Notice>}
      {asking}
    </li>
  )
}

/**
 * The suggestions waiting (Settings → humpback.network → Metadata), made to be gone through quickly: counted
 * first, and in groups that can be decided as one, by how much they ask. What only fills in
 * a blank comes first and can all be accepted at once; what would change something of yours
 * comes last, with what's there beside what's offered.
 */
export function MetadataReview() {
  const found = useSuggestionGroups()
  const decide = useDecideSuggestions()
  const [ask, asking] = useConfirm()
  if (found.isPending)
    return (
      <Card title="To review">
        <Spinner small />
      </Card>
    )
  if (found.isError)
    return (
      <Card title="To review">
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      </Card>
    )
  const groups = found.data
  const count = (change?: Change) => groups.filter((g) => !change || g.change === change).reduce((n, g) => n + g.count, 0)
  if (groups.length === 0)
    return (
      <Card title="To review">
        <p className="text-sm text-muted">Nothing is waiting. Changes to fields set to “Suggest” are offered here.</p>
      </Card>
    )
  const blanks = count('adds')
  return (
    <Card title="To review">
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <p className="min-w-0 flex-1 text-muted">
            <span className="font-medium text-text">{formatCount(count())}</span> {count() === 1 ? 'suggestion' : 'suggestions'} waiting:{' '}
            {formatCount(blanks)} fill in a blank, {formatCount(count('more'))} add detail, {formatCount(count('changes'))} would change
            something of yours.
          </p>
          {blanks > 1 && (
            <Button
              variant="primary"
              busy={decide.isPending}
              onClick={() =>
                ask({
                  title: `Accept all ${formatCount(blanks)} that fill in a blank?`,
                  body: 'Each adds something where there’s nothing now, so nothing of yours is changed. They’re applied now, and after every scan from then on.',
                  yes: 'Accept them',
                  then: () => decide.mutate({ accept: true, change: 'adds' }),
                })
              }
            >
              Accept all {formatCount(blanks)} that fill in a blank
            </Button>
          )}
        </div>
        {CHANGES.filter((c) => count(c.id) > 0).map((c) => (
          <section key={c.id} aria-label={c.title}>
            <h3 className="font-semibold">
              {c.title} <span className="font-normal tabular-nums text-muted">{formatCount(count(c.id))}</span>
            </h3>
            <p className="text-xs text-muted">{c.about}</p>
            <ul className="divide-y divide-border">
              {groups
                .filter((g) => g.change === c.id)
                .map((g) => (
                  <Group key={`${g.field}-${g.peer}`} group={g} />
                ))}
            </ul>
          </section>
        ))}
        {decide.isError && <Notice tone="error">{errorMessage(decide.error)}</Notice>}
        {asking}
      </div>
    </Card>
  )
}
