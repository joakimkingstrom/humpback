import { useId, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import {
  SUGGESTIONS_PAGE,
  useDecideSuggestions,
  useMetadata,
  useMetadataSuggestions,
  useSetMetadataRules,
  useTakeMetadataFrom,
  type Metadata,
  type MetadataServer,
  type MetadataSuggestion,
  type Rule,
  type Start,
} from '../api/metadata'
import { useConfirm } from '../components/Confirm'
import { iconButton } from '../components/looks'
import { Select } from '../components/Select'
import { Switch } from '../components/Switch'
import { Tooltip } from '../components/Tooltip'
import { Badge, Button, Card, Notice, Spinner } from '../components/ui'
import { formatCount, formatRelative } from '../format'
import { countryName } from '../places'

const FIELDS: { id: string; label: string; about: string }[] = [
  { id: 'genres', label: 'Genres', about: 'An album’s genres' },
  { id: 'dates', label: 'Release dates', about: 'When an album first came out' },
  { id: 'labels', label: 'Labels', about: 'The label an album is on' },
  { id: 'release_types', label: 'Release types', about: 'Album, EP, single, live, compilation…' },
  { id: 'countries', label: 'Countries', about: 'Where an artist is from' },
  { id: 'band_members', label: 'Band members', about: 'Who’s in a band, and when' },
  { id: 'identity', label: 'Titles', about: 'An album’s title and its tracks’ titles' },
]
const FIELD_LABEL = Object.fromEntries(FIELDS.map((f) => [f.id, f.label]))

const RULES: Record<Rule, string> = { never: 'Never', fill: 'Fill blanks', suggest: 'Suggest', replace: 'Replace' }

const STARTS: { value: Start | 'custom'; label: string }[] = [
  { value: 'add', label: 'Add to my tags, don’t change them' },
  { value: 'leave', label: 'Leave my tags alone (suggestions only)' },
  { value: 'keep', label: 'Keep everything up to date' },
  { value: 'custom', label: 'My own choices' },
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

/** The rules, field by field: what this server's own lookups and paired servers may do. */
function Rules({ now }: { now: Metadata }) {
  const set = useSetMetadataRules()
  const startLabel = useId()
  const starts = STARTS.filter((s) => s.value !== 'custom' || now.start === 'custom')
  const pick = (source: 'own' | 'friends', field: string, label: string) => (
    <Select<Rule>
      size="sm"
      className="w-36"
      label={`${label}: ${source === 'own' ? 'this server’s lookups' : 'paired servers'}`}
      value={now[source][field]}
      options={(now.choices[source]?.[field] ?? []).map((rule) => ({ value: rule, label: RULES[rule] }))}
      onChange={(rule) => set.mutate({ [source]: { [field]: rule } })}
    />
  )
  return (
    <Card title="What’s taken in">
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span id={startLabel} className="font-medium">
            Starting point
          </span>
          <Select<Start | 'custom'>
            labelledBy={startLabel}
            className="w-80 max-w-full"
            value={now.start as Start | 'custom'}
            options={starts}
            onChange={(start) => start !== 'custom' && set.mutate({ start })}
          />
          {set.isPending && <Spinner small />}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left">
            <thead className="text-xs text-muted">
              <tr>
                <th className="py-1 pr-3 font-normal">Field</th>
                <th className="py-1 pr-3 font-normal">This server’s lookups</th>
                <th className="py-1 pr-3 font-normal">Paired servers</th>
                <th className="py-1 font-normal">Taken in</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {FIELDS.map((f) => (
                <tr key={f.id}>
                  <td className="py-2 pr-3">
                    <span className="block font-medium">{f.label}</span>
                    <span className="block text-xs text-muted">{f.about}</span>
                  </td>
                  <td className="py-2 pr-3">{pick('own', f.id, f.label)}</td>
                  <td className="py-2 pr-3">{pick('friends', f.id, f.label)}</td>
                  <td className="py-2 text-muted">{now.applied[f.id] ? formatCount(now.applied[f.id]) : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="list-disc space-y-1 pl-5 text-muted">
          <li>
            <b className="font-medium text-text">Never</b> leaves a field as your tags have it.{' '}
            <b className="font-medium text-text">Fill blanks</b> adds only where the tags say nothing.{' '}
            <b className="font-medium text-text">Suggest</b> offers a change for you to accept or refuse below.{' '}
            <b className="font-medium text-text">Replace</b> keeps the field in step with MusicBrainz.
          </li>
          <li>Titles are never changed by themselves: the most any choice does is suggest a whole album’s titles at once.</li>
          <li>What’s taken in is kept in Humpback’s database. Your music files aren’t changed.</li>
        </ul>
        <p className="text-muted">
          {formatCount(now.held)} {now.held === 1 ? 'release' : 'releases'} asked about on MusicBrainz
          {now.waiting > 0 ? `, ${formatCount(now.waiting)} to go (a few hundred an hour)` : ''}
          {now.given > 0 ? ` · ${formatCount(now.given)} answers from paired servers` : ''}
          {now.applied_at ? ` · gone through ${formatRelative(now.applied_at)}` : ''}
        </p>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}

/** What a claim's key is about, in words. */
function about(key: string): string {
  const [kind, id] = key.split('/')
  const what = kind === 'release' ? 'A release' : kind === 'country' ? 'An artist’s country' : 'A band’s members'
  return `${what} (${id})`
}

function Server({ server }: { server: MetadataServer }) {
  const take = useTakeMetadataFrom()
  const [ask, asking] = useConfirm()
  const label = useId()
  const change = (on: boolean) => {
    if (on) take.mutate({ peerId: server.peer_id, take: true })
    else
      ask({
        title: `Stop taking metadata from ${server.name}?`,
        body: 'Everything it gave is taken out, and this server asks MusicBrainz itself.',
        yes: 'Stop',
        then: () => take.mutate({ peerId: server.peer_id, take: false }),
      })
  }
  return (
    <li className="space-y-2 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="min-w-0 flex-1">
          <span id={label} className="flex flex-wrap items-center gap-2 font-medium">
            {server.name}
            {server.stopped_at && <Badge>Stopped</Badge>}
          </span>
          <span className="block text-xs text-muted">
            {server.take
              ? `${formatCount(server.taken)} answers taken${server.taken_at ? `, the last ${formatRelative(server.taken_at)}` : ''} · ${formatCount(server.checked)} checked against MusicBrainz${server.mismatches ? `, ${formatCount(server.mismatches)} didn’t match` : ''}`
              : 'Its metadata isn’t taken.'}
          </span>
        </span>
        <Switch on={server.take && !server.stopped_at} onChange={change} labelledBy={label} disabled={take.isPending} />
      </div>
      {server.problem && <Notice tone={server.stopped_at ? 'error' : 'warn'}>{server.problem}</Notice>}
      {server.evidence.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">The answers that didn’t match ({server.evidence.length})</summary>
          <ul className="mt-2 space-y-2">
            {server.evidence.map((e, i) => (
              <li key={i} className="space-y-1">
                <span className="block text-text">{about(String(e.key))}</span>
                <span className="block break-all">It said: {JSON.stringify(e.said)}</span>
                <span className="block break-all">MusicBrainz says: {JSON.stringify(e.found)}</span>
                <span className="block break-all font-mono">Signed pack {String(e.pack)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {take.isError && <Notice tone="error">{errorMessage(take.error)}</Notice>}
      {asking}
    </li>
  )
}

type Titles = { title?: string | null; tracks?: [number, number, string][] }

/** A suggestion's value in words: what it is now, or what's offered. */
function shown(field: string, value: Record<string, unknown>): ReactNode {
  if (field === 'genres') return ((value.genres as string[] | undefined) ?? []).join(', ') || 'None'
  if (field === 'dates') return (value.date as string | null) ?? 'None'
  if (field === 'labels') return (value.label as string | null) ?? 'None'
  if (field === 'release_types') return (value.type as string | null) ?? 'None'
  if (field === 'countries') return value.code ? countryName(String(value.code)) : 'Not known'
  if (field === 'band_members') {
    const members = (value.members as { name: string }[] | undefined) ?? []
    return members.length ? members.map((m) => m.name).join(', ') : 'Not known'
  }
  const titles = value as Titles
  return (
    <span className="block space-y-0.5">
      {titles.title && <span className="block">{titles.title}</span>}
      {(titles.tracks ?? []).map(([disc, number, title]) => (
        <span key={`${disc}-${number}`} className="block">
          {disc}.{number} {title}
        </span>
      ))}
    </span>
  )
}

function Suggestion({ item }: { item: MetadataSuggestion }) {
  const decide = useDecideSuggestions()
  const name = item.artist ? `${item.artist} · ${item.title}` : item.title
  return (
    <li className="flex flex-wrap items-start gap-3 py-3 text-sm">
      <span className="min-w-0 flex-1 space-y-1">
        <span className="flex flex-wrap items-center gap-2 font-medium">
          {name}
          <Badge>{FIELD_LABEL[item.field] ?? item.field}</Badge>
        </span>
        <span className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
          <span className="min-w-0">
            <span className="block text-xs text-muted">Now</span>
            <span className="block break-words text-muted">{shown(item.field, item.was)}</span>
          </span>
          <span className="min-w-0">
            <span className="block text-xs text-muted">Suggested by {item.by ?? 'MusicBrainz'}</span>
            <span className="block break-words">{shown(item.field, item.value)}</span>
          </span>
        </span>
      </span>
      <span className="flex shrink-0 gap-1">
        <Tooltip content="Accept">
          <button
            type="button"
            aria-label={`Accept: ${name}, ${FIELD_LABEL[item.field] ?? item.field}`}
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
            aria-label={`Refuse: ${name}, ${FIELD_LABEL[item.field] ?? item.field}`}
            disabled={decide.isPending}
            onClick={() => decide.mutate({ accept: false, ids: [item.id] })}
            className={iconButton}
          >
            <CrossIcon />
          </button>
        </Tooltip>
      </span>
      {decide.isError && <Notice tone="error">{errorMessage(decide.error)}</Notice>}
    </li>
  )
}

/** The suggestions waiting: one field at a time, each accepted or refused, or all at once. */
function Review({ open }: { open: Record<string, number> }) {
  const waiting = FIELDS.filter((f) => open[f.id])
  const [picked, setPicked] = useState<string | null>(null)
  const [page, setPage] = useState(0)
  const field = waiting.some((f) => f.id === picked) ? picked : (waiting[0]?.id ?? null)
  const found = useMetadataSuggestions(field, page, field !== null)
  const decide = useDecideSuggestions()
  const [ask, asking] = useConfirm()
  const fieldLabel = useId()
  if (field === null)
    return (
      <Card title="To review">
        <p className="text-sm text-muted">Nothing is waiting. Changes to fields set to “Suggest” are offered here.</p>
      </Card>
    )
  const count = open[field] ?? 0
  const pages = Math.ceil((found.data?.total ?? 0) / SUGGESTIONS_PAGE)
  const all = (accept: boolean) =>
    ask({
      title: `${accept ? 'Accept' : 'Refuse'} all ${formatCount(count)} suggestions for ${FIELD_LABEL[field].toLowerCase()}?`,
      body: accept
        ? 'They’re applied now, and after every scan from then on.'
        : 'They aren’t offered again, unless what’s suggested changes.',
      yes: accept ? 'Accept all' : 'Refuse all',
      then: () => decide.mutate({ accept, field }, { onSuccess: () => setPage(0) }),
    })
  return (
    <Card title="To review">
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span id={fieldLabel} className="sr-only">
            Field
          </span>
          <Select<string>
            labelledBy={fieldLabel}
            className="w-64 max-w-full"
            value={field}
            options={waiting.map((f) => ({ value: f.id, label: `${f.label} (${formatCount(open[f.id])})` }))}
            onChange={(id) => {
              setPicked(id)
              setPage(0)
            }}
          />
          <span className="flex-1" />
          <Button size="sm" busy={decide.isPending} onClick={() => all(true)}>
            Accept all
          </Button>
          <Button size="sm" variant="ghost" disabled={decide.isPending} onClick={() => all(false)}>
            Refuse all
          </Button>
        </div>
        {found.isPending ? (
          <Spinner />
        ) : found.isError ? (
          <Notice tone="error">{errorMessage(found.error)}</Notice>
        ) : (
          <ul className="divide-y divide-border">
            {found.data.items.map((item) => (
              <Suggestion key={item.id} item={item} />
            ))}
          </ul>
        )}
        {pages > 1 && (
          <div className="flex items-center justify-center gap-3 text-muted">
            <Button size="sm" variant="ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>
              Earlier
            </Button>
            <span>
              {page + 1} of {pages}
            </span>
            <Button size="sm" variant="ghost" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
              Later
            </Button>
          </div>
        )}
        {decide.isError && <Notice tone="error">{errorMessage(decide.error)}</Notice>}
        {asking}
      </div>
    </Card>
  )
}

/**
 * Settings → Metadata (admins): what this server does with what it looks up on MusicBrainz
 * and what paired servers pass on, field by field; which paired servers' metadata it takes;
 * and the suggestions to accept or refuse.
 */
export function MetadataSettingsPage() {
  const found = useMetadata()
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        Humpback asks MusicBrainz about the releases and artists in your library, and can ask the servers you’re paired with first, so each
        thing is looked up once between you. You choose what that may change, field by field.
      </p>
      {!now.has_library && <Notice>This is for a library of your own files: set up a music folder first (Settings → Music files).</Notice>}
      <Rules now={now} />
      <Card title="Paired servers">
        {now.servers.length === 0 ? (
          <p className="text-sm text-muted">
            None yet. Pair with a friend’s server on{' '}
            <Link to="/settings/other-servers" className="underline">
              Other servers
            </Link>
            .
          </p>
        ) : (
          <div className="space-y-2">
            <p className="text-sm text-muted">
              Taking a server’s metadata is off until you turn it on. About one answer in a hundred is checked against MusicBrainz; a server
              whose answers keep failing is stopped, and everything it gave is taken out. Each paired server can ask this one for what it
              has looked up itself.
            </p>
            <ul className="divide-y divide-border">
              {now.servers.map((server) => (
                <Server key={server.peer_id} server={server} />
              ))}
            </ul>
          </div>
        )}
      </Card>
      <Review open={now.open} />
    </div>
  )
}
