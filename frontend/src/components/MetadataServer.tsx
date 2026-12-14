import { useId, useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import {
  useCheckMetadataFrom,
  useDecideMetadataFrom,
  useMetadataMismatches,
  useTakeMetadataFrom,
  type MetadataMismatch,
  type MetadataServer as Server,
} from '../api/metadata'
import { formatAbout, formatCount, formatRelative } from '../format'
import { countryName } from '../places'
import { useConfirm } from './Confirm'
import { statTile } from './looks'
import { Switch } from './Switch'
import { Badge, Button, Notice, ProgressBar, Spinner } from './ui'

/** Seconds an answer takes to check: MusicBrainz is asked once a second, with a pause. */
const SECONDS_EACH = 2

const KINDS = { release: 'Release', country: 'Country', members: 'Band members', cover: 'Cover' } as const

type Release = {
  missing?: boolean
  title?: string
  artist?: string
  type?: string | null
  first_released?: string | null
  label?: string | null
  genres?: string[]
  tracks?: [number, number, string][]
}

const RELEASE_FIELDS: [keyof Release, string][] = [
  ['title', 'Title'],
  ['artist', 'Artist'],
  ['type', 'Release type'],
  ['first_released', 'First released'],
  ['label', 'Label'],
]

const none = (text: string | null | undefined) => text || 'Nothing'

/** Where what a server said differs from what MusicBrainz says: a row a field, in words. */
function differences(item: MetadataMismatch): { field: string; said: string; found: string }[] {
  if (item.kind === 'country') {
    const name = (v: Record<string, unknown>) => (v.code ? countryName(String(v.code)) : 'Not known')
    return [{ field: 'Country', said: name(item.said), found: name(item.found) }]
  }
  if (item.kind === 'members') {
    const names = (v: Record<string, unknown>) => {
      const members = (v.members as { name: string; current?: boolean }[] | undefined) ?? []
      return members.length ? members.map((m) => (m.current ? m.name : `${m.name} (former)`)).join(', ') : 'Not a band'
    }
    return [{ field: 'Members', said: names(item.said), found: names(item.found) }]
  }
  if (item.kind === 'cover') {
    const whose = (v: Record<string, unknown>) => {
      if (v.cover == null) return 'Not known'
      if (!v.cover) return 'Not a cover'
      const by = ((v.by as { name: string }[] | undefined) ?? []).map((one) => one.name)
      const who = (v.name as string | null) ?? (by.length ? `one of ${by.slice(0, 5).join(', ')}` : 'nobody named')
      return `${who} · ${(v.title as string | null) ?? 'a track'}`
    }
    return [{ field: 'Cover of', said: whose(item.said), found: whose(item.found) }]
  }
  const said = item.said as Release
  const found = item.found as Release
  if (said.missing || found.missing) {
    const there = (r: Release) => (r.missing ? 'No such release' : `${r.artist ?? ''} · ${r.title ?? ''}`)
    return [{ field: 'Release', said: there(said), found: there(found) }]
  }
  const out = RELEASE_FIELDS.filter(([name]) => (said[name] ?? null) !== (found[name] ?? null)).map(([name, field]) => ({
    field,
    said: none(said[name] as string | null),
    found: none(found[name] as string | null),
  }))
  const genres = (r: Release) => (r.genres ?? []).join(', ')
  if (genres(said) !== genres(found)) out.push({ field: 'Genres', said: none(genres(said)), found: none(genres(found)) })
  const theirs = new Map((said.tracks ?? []).map(([disc, number, title]) => [`${disc}.${number}`, title]))
  const real = new Map((found.tracks ?? []).map(([disc, number, title]) => [`${disc}.${number}`, title]))
  for (const place of new Set([...theirs.keys(), ...real.keys()]))
    if (theirs.get(place) !== real.get(place))
      out.push({ field: `Track ${place}`, said: none(theirs.get(place)), found: none(real.get(place)) })
  return out
}

function Tile({ label, value, tone }: { label: string; value: number; tone?: 'bad' }) {
  return (
    <div className={`${statTile} px-3 py-2`}>
      <p className="text-xs text-muted">{label}</p>
      <p className={`text-lg font-semibold tabular-nums ${tone === 'bad' && value > 0 ? 'text-danger' : ''}`}>{formatCount(value)}</p>
    </div>
  )
}

const PAGE = 20

/** The answers that didn't match, each as what the server said beside what MusicBrainz says. */
function Mismatches({ server, total }: { server: Server; total: number }) {
  const [open, setOpen] = useState(false)
  const [shown, setShown] = useState(PAGE)
  const found = useMetadataMismatches(server.peer_id, shown, open)
  return (
    <div className="space-y-2">
      <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Hide' : 'Show'} what didn’t match ({formatCount(total)})
      </Button>
      {open &&
        (found.isPending ? (
          <Spinner small />
        ) : found.isError ? (
          <Notice tone="error">{errorMessage(found.error)}</Notice>
        ) : (
          <>
            <p className="text-xs text-muted">None of these are in use: MusicBrainz’s own answer is used for each.</p>
            <ul className="divide-y divide-border rounded-lg border border-border">
              {found.data.items.map((item) => (
                <li key={item.key} className="space-y-1 px-3 py-2">
                  <span className="flex flex-wrap items-center gap-2 font-medium">
                    {item.title ? (item.artist ? `${item.artist} · ${item.title}` : item.title) : 'No longer in your library'}
                    <Badge>{KINDS[item.kind]}</Badge>
                  </span>
                  <table className="w-full text-left text-xs">
                    <thead className="text-muted">
                      <tr>
                        <th className="w-1/5 py-0.5 pr-2 font-normal">Field</th>
                        <th className="w-2/5 py-0.5 pr-2 font-normal">{server.name} said</th>
                        <th className="w-2/5 py-0.5 font-normal">MusicBrainz says</th>
                      </tr>
                    </thead>
                    <tbody>
                      {differences(item).map((d) => (
                        <tr key={d.field} className="align-top">
                          <td className="py-0.5 pr-2 text-muted">{d.field}</td>
                          <td className="break-words py-0.5 pr-2 text-danger">{d.said}</td>
                          <td className="break-words py-0.5">{d.found}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </li>
              ))}
            </ul>
            {found.data.total > found.data.items.length && (
              <Button size="sm" variant="ghost" busy={found.isFetching} onClick={() => setShown(shown + PAGE)}>
                Show more
              </Button>
            )}
          </>
        ))}
    </div>
  )
}

/**
 * One paired server on Settings → humpback.network → Metadata: whether its metadata is taken, how its answers
 * have checked out against MusicBrainz, and, when it was stopped, what to do with what it
 * gave. Nobody should have to read through thousands of answers: the rest can be checked
 * in the background, and only what differs is shown.
 */
export function MetadataServer({ server }: { server: Server }) {
  const take = useTakeMetadataFrom()
  const check = useCheckMetadataFrom()
  const decide = useDecideMetadataFrom()
  const [ask, asking] = useConfirm()
  const label = useId()
  const sum = (what: 'ok' | 'near' | 'mismatch' | 'due' | 'unchecked') =>
    Object.values(server.answers).reduce((total, kind) => total + (kind[what] ?? 0), 0)
  const [ok, near, mismatch, due, unchecked] = [sum('ok'), sum('near'), sum('mismatch'), sum('due'), sum('unchecked')]
  const held = ok + near + mismatch + due + unchecked
  const stopped = Boolean(server.stopped_at)
  const remove = () =>
    ask({
      title: `Remove everything ${server.name} shared?`,
      body: `${formatCount(held)} answers are removed, along with what they filled in and suggested. This server looks things up on MusicBrainz itself instead.`,
      yes: 'Remove it all',
      danger: true,
      then: () => (stopped ? decide.mutate({ peerId: server.peer_id, keep: false }) : take.mutate({ peerId: server.peer_id, take: false })),
    })
  const change = (on: boolean) => {
    if (on) take.mutate({ peerId: server.peer_id, take: true })
    else remove()
  }
  let status: ReactNode = 'Not requesting metadata.'
  if (stopped) status = `Stopped ${formatRelative(server.stopped_at!)}: nothing more is requested.`
  else if (server.take)
    status = `${formatCount(server.taken)} answers received${server.passed ? ` (${formatCount(server.passed)} passed on from other servers)` : ''}${server.taken_at ? `, the last ${formatRelative(server.taken_at)}` : ''}`
  const busy = take.isPending || check.isPending || decide.isPending
  const failed = take.error ?? check.error ?? decide.error
  return (
    <li className="space-y-3 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <span className="min-w-0 flex-1">
          <span id={label} className="flex flex-wrap items-center gap-2 font-medium">
            {server.name}
            {stopped && <Badge>{server.kept_at ? 'Stopped · kept' : 'Stopped'}</Badge>}
          </span>
          <span className="block text-xs text-muted">{status}</span>
        </span>
        <Switch on={server.take && !stopped} onChange={change} labelledBy={label} disabled={busy} />
      </div>
      {server.problem && <Notice tone={stopped ? 'error' : 'warn'}>{server.problem}</Notice>}
      {stopped && !server.kept_at && (
        <p className="text-muted">
          What was shared is still in use, except the answers that didn’t match: for those, MusicBrainz’s own is used.{' '}
          {unchecked > 0 ? 'Check the rest, then keep what’s there or remove it.' : 'Keep what’s there, or remove it.'}
        </p>
      )}
      {held > 0 && (
        <>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Tile label="Answers" value={held} />
            <Tile label="Match MusicBrainz" value={ok} />
            {near > 0 && <Tile label="Slightly off" value={near} />}
            <Tile label="Didn’t match" value={mismatch} tone="bad" />
            <Tile label="Not checked" value={unchecked + due} />
          </div>
          {near > 0 && (
            <p className="text-xs text-muted">
              Slightly off: a spelling, an accent, or a less exact date. The source’s own answer is used for those, and they don’t count
              against the server.
            </p>
          )}
          {due > 0 && (
            <div className="space-y-1">
              <p className="text-xs text-muted">
                {formatCount(due)} waiting to be checked against MusicBrainz, {formatAbout(due * SECONDS_EACH)} when it’s their turn. You
                can leave this page.
              </p>
              <ProgressBar label={`Checking ${server.name}’s answers`} done={ok + mismatch} total={held} />
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {unchecked > 0 && (
              <Button
                size="sm"
                variant={stopped ? 'primary' : 'secondary'}
                busy={check.isPending}
                onClick={() => check.mutate(server.peer_id)}
              >
                Check {mismatch + ok > 0 ? 'the rest' : 'them all'} against MusicBrainz
              </Button>
            )}
            {unchecked > 0 && <span className="text-xs text-muted">{formatAbout(unchecked * SECONDS_EACH)}, in the background</span>}
            {stopped && (
              <>
                <span className="flex-1" />
                {!server.kept_at && (
                  <Button size="sm" busy={decide.isPending} onClick={() => decide.mutate({ peerId: server.peer_id, keep: true })}>
                    Keep what’s there
                  </Button>
                )}
                <Button size="sm" variant="ghost" className="text-danger" disabled={busy} onClick={remove}>
                  Remove everything shared
                </Button>
              </>
            )}
          </div>
          {mismatch > 0 && <Mismatches server={server} total={mismatch} />}
        </>
      )}
      {failed && <Notice tone="error">{errorMessage(failed)}</Notice>}
      {asking}
    </li>
  )
}
