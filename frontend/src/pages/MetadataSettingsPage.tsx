import { useId } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useMetadata, useSetMetadataPassed, useSetMetadataRules, type Metadata, type Rule, type Start } from '../api/metadata'
import { Stepper } from '../components/controls'
import { MetadataReview } from '../components/MetadataReview'
import { MetadataServer } from '../components/MetadataServer'
import { Select } from '../components/Select'
import { TagWritingCard } from '../components/TagWritingCard'
import { useActiveLibrary } from '../api/library'
import { Card, Notice, Spinner } from '../components/ui'
import { formatCount, formatRelative } from '../format'

const FIELDS: { id: string; label: string; about: string }[] = [
  { id: 'genres', label: 'Genres', about: 'An album’s genres' },
  { id: 'dates', label: 'Release dates', about: 'When an album first came out' },
  { id: 'labels', label: 'Labels', about: 'The label an album is on' },
  { id: 'release_types', label: 'Release types', about: 'Album, EP, single, live, compilation…' },
  // (From Cover songs' lookups; between paired servers by MusicBrainz ID.)
  { id: 'original_artists', label: 'Original artist', about: 'Whose track a cover is' },
  { id: 'countries', label: 'Countries', about: 'Where an artist is from' },
  { id: 'band_members', label: 'Band members', about: 'Who’s in a band, and when' },
  { id: 'identity', label: 'Titles', about: 'An album’s title and its track titles' },
]

const RULES: Record<Rule, string> = { never: 'Never', fill: 'Fill blanks', suggest: 'Suggest', replace: 'Replace' }

const STARTS: { value: Start | 'custom'; label: string }[] = [
  { value: 'add', label: 'Add to my tags, don’t change them' },
  { value: 'leave', label: "Don't change my tags (suggestions only)" },
  { value: 'keep', label: 'Keep everything up to date' },
  { value: 'custom', label: 'My own choices' },
]

/** What a paired server passes on from servers this one isn't paired with: after how long. */
function PassedOn({ now }: { now: Metadata }) {
  const set = useSetMetadataPassed()
  const days = now.passed_days
  return (
    <div className="space-y-2 border-t border-border pt-3">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span>From other servers, through a paired one: accepted once the paired server has had it for</span>
        <Stepper
          label="Days a paired server must have had data before passing it on"
          value={days}
          min={0}
          max={365}
          onChange={(value) => Number.isFinite(value) && value !== days && set.mutate(Math.round(value))}
        />
        <span>{days === 1 ? 'day' : 'days'}</span>
      </div>
      <p className="text-sm text-muted">
        {days === 0
          ? 'Nothing a paired server passes on from other servers is accepted: only what it looked up itself.'
          : 'Paired servers also share what they received from servers you aren’t paired with, still signed by the server that looked it up. The days give the paired server’s own checks time to catch wrong answers. After that it counts as the paired server’s own: the same rules, the same checks, and wrong answers count against the server that passed them on. Set to 0 to accept only what a paired server looked up itself.'}
      </p>
      {set.error && <Notice tone="error">{errorMessage(set.error)}</Notice>}
    </div>
  )
}

/** The rules, field by field: what this server's own lookups and paired servers may do. */
function Rules({ now }: { now: Metadata }) {
  const set = useSetMetadataRules()
  const startLabel = useId()
  const starts = STARTS.filter((s) => s.value !== 'custom' || now.start === 'custom')
  const WHOSE = { own: 'this server’s lookups', friends: 'paired servers', network: 'humpback.network' }
  const pick = (source: 'own' | 'friends' | 'network', field: string, label: string) => {
    const choices = now.choices[source]?.[field] ?? []
    // (A source that has no say about a field: nothing to choose.)
    if (choices.length < 2) return <span className="text-muted">–</span>
    return (
      <Select<Rule>
        size="sm"
        className="w-36"
        label={`${label}: ${WHOSE[source]}`}
        value={now[source][field]}
        options={choices.map((rule) => ({ value: rule, label: RULES[rule] }))}
        onChange={(rule) => set.mutate({ [source]: { [field]: rule } })}
      />
    )
  }
  return (
    <Card title="Ingest">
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
                <th className="py-1 pr-3 font-normal">humpback.network</th>
                <th className="py-1 font-normal">Ingested</th>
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
                  <td className="py-2 pr-3">{pick('network', f.id, f.label)}</td>
                  <td className="py-2 text-muted">{now.applied[f.id] ? formatCount(now.applied[f.id]) : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="list-disc space-y-1 pl-5 text-muted">
          <li>
            <b className="font-medium text-text">Never</b> keeps a field as your tags have it.{' '}
            <b className="font-medium text-text">Fill blanks</b> adds only where the tags say nothing.{' '}
            <b className="font-medium text-text">Suggest</b> suggests a change for you to accept or decline below.{' '}
            <b className="font-medium text-text">Replace</b> keeps the field in sync with MusicBrainz.
          </li>
          <li>
            The original artist of a cover comes from Cover songs (SecondHandSongs and MusicBrainz), alongside your files' Original artist
            tag. A cover you mark manually always counts.
          </li>
          <li>
            <b className="font-medium text-text">humpback.network</b> is what three trusted servers on unrelated networks agree on (when
            this server is part of humpback.network: General). Fill blanks only adds what’s established (five servers, each for a month);
            the rest is suggested. It’s only for what an album’s tags hold, never replaces what’s there, and gives way to this server’s own
            lookup as soon as there is one.
          </li>
          <li>Titles are never changed automatically. At most, a whole album’s titles are suggested at once.</li>
          <li>What’s imported is kept in Humpback’s database. Your music files aren’t changed, unless you choose so below.</li>
        </ul>
        <p className="text-muted">
          {formatCount(now.held)} {now.held === 1 ? 'release' : 'releases'} asked about on MusicBrainz
          {now.waiting > 0 ? `, ${formatCount(now.waiting)} to go (a few hundred per hour)` : ''}
          {now.given > 0 ? ` · ${formatCount(now.given)} answers from paired servers` : ''}
          {now.applied_at ? ` · processed ${formatRelative(now.applied_at)}` : ''}
        </p>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}

/**
 * Settings → humpback.network → Metadata (admins): what this server does with what it looks up on MusicBrainz
 * and what paired servers pass on, field by field; which paired servers' metadata it takes;
 * and the suggestions to accept or refuse.
 */
export function MetadataSettingsPage() {
  const found = useMetadata()
  const library = useActiveLibrary().active
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <div className="space-y-4">
      {!now.has_library && <Notice>This is for a library of your own files. Set up a music folder first (Settings → Library).</Notice>}
      <Card title="Sharing">
        {now.servers.length === 0 ? (
          <p className="text-sm text-muted">
            None yet. Pair with a friend’s server on{' '}
            <Link to="/settings/common/network/sharing" className="underline">
              Sharing
            </Link>
            .
          </p>
        ) : (
          <div className="space-y-2">
            <p className="text-sm text-muted">
              Requesting metadata from a server is off until you turn it on. About one answer in a hundred is checked against MusicBrainz. A
              server whose answers keep failing is stopped: nothing more is requested, and you decide what happens to what it shared. Paired
              servers can always request what this server has looked up itself.
            </p>
            <ul className="divide-y divide-border">
              {now.servers.map((server) => (
                <MetadataServer key={server.peer_id} server={server} />
              ))}
            </ul>
            <PassedOn now={now} />
          </div>
        )}
      </Card>
      <Rules now={now} />
      {library?.is_owner && <TagWritingCard libraryId={library.id} />}
      <MetadataReview />
    </div>
  )
}
