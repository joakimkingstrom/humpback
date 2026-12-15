import { useState, type FormEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useMe, useSetPreferences } from '../api/hooks'
import {
  useConnectListenBrainz,
  useDeleteListens,
  useDeletingScrobbles,
  useDisconnectListenBrainz,
  useListenBrainz,
  useListenBrainzImport,
  useListenBrainzSend,
  useImportFile,
  useLastFmStatus,
  useOtherImport,
  usePlexCapture,
  useResumeImport,
  useStartLastFmImport,
  useStartListenBrainzImport,
  useStartListenBrainzSend,
  useStartLibreFmImport,
  useStartMalojaImport,
  type FileImport,
  type ListenSource,
} from '../api/listens'
import { FilePicker, Stepper } from '../components/controls'
import { JobStop } from '../components/JobStop'
import { Button, Card, Help, Notice, Spinner } from '../components/ui'
import { fieldClass } from '../components/looks'
import { formatCount, formatRelative } from '../format'

/** From 1 Dec 2026 Last.fm only lets Last.fm Pro subscribers' keys read scrobbles (imports);
 * scrobbling to it works with any key. */
const BEFORE_LASTFM_PRO = Date.now() < Date.UTC(2026, 11, 1)

const inputClass = `w-full ${fieldClass}`

const NOUN: Partial<Record<string, string>> = {
  lastfm: 'scrobbles',
  librefm: 'scrobbles',
  maloja: 'scrobbles',
  spotify: 'scrobbles',
  applemusic: 'scrobbles',
}

export function PlexPlaysCard() {
  const capture = usePlexCapture()
  return (
    <Card
      help="Humpback imports a Plex server's play history each time the server is synced, including scrobbles from before you connected. The same play scrobbled to Last.fm too only counts once."
      title="Import from Plex"
    >
      {capture.isPending ? (
        <Spinner small />
      ) : capture.isError ? (
        <Notice tone="error">{errorMessage(capture.error)}</Notice>
      ) : capture.data.length === 0 ? (
        <p className="text-sm text-muted">
          <Link to="/settings/common/library/folders" className="text-accent underline">
            Connect a server
          </Link>{' '}
          to start.
        </p>
      ) : (
        <ul className="divide-y divide-border">
          {capture.data.map((s) => (
            <li key={s.library_id} className="space-y-1 py-2 first:pt-0 last:pb-0">
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span className="font-medium">{s.server_name}</span>
                <span className="text-muted tabular-nums">
                  {formatCount(s.listens)} {s.listens === 1 ? 'scrobble' : 'scrobbles'}
                </span>
              </div>
              <p className="text-xs text-muted">{describeCapture(s)}</p>
              {s.error && <Notice tone="error">{s.error}</Notice>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function describeCapture(s: Schemas['PlexCaptureOut']): string {
  if (!s.checked_at) return 'Waiting for the first library sync to finish.'
  if (!s.backfilled) return 'Reading past scrobbles…'
  return `Checked ${formatRelative(s.checked_at)}.`
}

function ImportProgress({ job }: { job: Schemas['ListenImportOut'] }) {
  const noun = NOUN[job.source] ?? 'scrobbles'
  const { done = 0, total = 0 } = job.progress as { done?: number; total?: number }
  const pct = total ? Math.min(100, Math.round((done / total) * 100)) : null
  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex justify-between gap-3 text-sm">
        <span>{job.status === 'queued' ? 'Waiting for the background worker…' : `Importing ${job.username}'s ${noun}…`}</span>
        {total > 0 && (
          <span className="text-muted tabular-nums">
            {formatCount(done)} / {formatCount(total)}
          </span>
        )}
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div
          className={`h-full rounded-full bg-accent transition-[width] ${pct === null ? 'w-1/3 animate-pulse' : ''}`}
          style={pct === null ? undefined : { width: `${pct}%` }}
        />
      </div>
      <JobStop
        kind="imports"
        jobId={job.id}
        requested={job.stop_requested}
        what="the import"
        keeps={`Stop keeps the ${noun} imported so far; resuming carries on.`}
        cancel={
          <p>
            The {noun} this import has added so far are removed from your history again (ones that were here already stay). Importing again
            starts from the beginning.
          </p>
        }
      />
    </div>
  )
}

function LastImport({ job }: { job: Schemas['ListenImportOut'] }) {
  const noun = NOUN[job.source] ?? 'scrobbles'
  const resume = useResumeImport()
  const added = Number(job.stats.added ?? 0)
  const read = Number((job.progress as { done?: number }).done ?? 0)
  const when = job.finished_at ? formatRelative(job.finished_at) : ''
  if (job.status === 'failed') {
    const cancelled = job.stop_requested === 'cancel'
    return (
      <div className="space-y-3">
        <Notice tone={job.stop_requested ? 'info' : 'error'}>
          The import of {job.username}'s {noun} {cancelled ? 'was cancelled' : 'stopped'} {when}: {job.error ?? 'unknown error'}
        </Notice>
        {!cancelled && (
          <p className="text-sm text-muted">
            {formatCount(added)} scrobbles were saved before it stopped. Resuming continues where it left off.
          </p>
        )}
        <Button busy={resume.isPending} onClick={() => resume.mutate(job.id)}>
          {cancelled ? 'Import again' : 'Resume import'}
        </Button>
        {resume.isError && <Notice tone="error">{errorMessage(resume.error)}</Notice>}
      </div>
    )
  }
  return (
    <p className="text-sm text-muted">
      Imported {when} from {job.username}: {formatCount(added)} new {added === 1 ? 'scrobble' : 'scrobbles'}
      {read > added && ` (${formatCount(read - added)} were already here)`}.{' '}
      <Link to="/history" className="text-accent underline">
        View history
      </Link>
    </p>
  )
}

export function LastFmImportCard({ isAdmin }: { isAdmin: boolean }) {
  const status = useLastFmStatus()
  const start = useStartLastFmImport()
  const [username, setUsername] = useState<string | null>(null)

  if (status.isPending)
    return (
      <Card title="Import from Last.fm">
        <Spinner small />
      </Card>
    )
  if (status.isError)
    return (
      <Card title="Import from Last.fm">
        <Notice tone="error">{errorMessage(status.error)}</Notice>
      </Card>
    )
  const { available, active, last } = status.data
  const name = username ?? status.data.username ?? ''
  const valid = /^[A-Za-z][A-Za-z0-9_-]{1,14}$/.test(name.trim())
  const repeat = last?.status === 'succeeded' && last.username.toLowerCase() === name.trim().toLowerCase()

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (valid) start.mutate(name.trim())
  }

  return (
    <Card
      help="Copies your scrobbles into your listening history here. Nothing is changed on Last.fm. Running it again only fetches scrobbles added since the last import."
      title="Import from Last.fm"
    >
      <div className="space-y-4">
        {BEFORE_LASTFM_PRO && (
          <Notice tone="warn">
            From 1 December 2026, Last.fm only lets apps read scrobbles if the app's API key belongs to a Last.fm Pro subscriber. Import
            before then to be safe.
          </Notice>
        )}
        {!available ? (
          <Notice>
            Last.fm import isn't set up on this server yet.{' '}
            {isAdmin ? (
              <>
                Add a Last.fm API key in{' '}
                <Link to="/settings/you/account/scrobbling" className="underline">
                  Settings → Account → Scrobbling
                </Link>
                .
              </>
            ) : (
              'Ask an admin to add a Last.fm API key.'
            )}
          </Notice>
        ) : active ? (
          <ImportProgress job={active} />
        ) : (
          <>
            {last && <LastImport job={last} />}
            <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
              <label className="min-w-0 flex-1">
                <span className="mb-1 block text-sm font-medium">Last.fm username</span>
                <input
                  value={name}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  maxLength={15}
                  className={inputClass}
                />
              </label>
              <Button type="submit" variant="primary" disabled={!valid} busy={start.isPending}>
                {repeat ? 'Import new scrobbles' : 'Import'}
              </Button>
            </form>
            <p className="text-xs text-muted">Your profile's recent listening must be public (Last.fm → Settings → Privacy).</p>
          </>
        )}
        {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
      </div>
    </Card>
  )
}

export function ListenBrainzImportCard() {
  const status = useListenBrainzImport()
  const start = useStartListenBrainzImport()
  const [username, setUsername] = useState<string | null>(null)

  if (status.isPending)
    return (
      <Card title="Import from ListenBrainz">
        <Spinner small />
      </Card>
    )
  if (status.isError)
    return (
      <Card title="Import from ListenBrainz">
        <Notice tone="error">{errorMessage(status.error)}</Notice>
      </Card>
    )
  const { active, last } = status.data
  const name = username ?? status.data.username ?? ''
  const valid = /^[^/?#\s][^/?#]{0,63}$/.test(name.trim())
  const repeat = last?.status === 'succeeded' && last.username === name.trim()

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (valid) start.mutate(name.trim())
  }

  return (
    <Card
      help="Copies a ListenBrainz user's public scrobbles into your history. Useful after 1 December if you've moved your Last.fm history to ListenBrainz with its own importer. Scrobbles you also have from Last.fm or from playing your library count once."
      title="Import from ListenBrainz"
    >
      <div className="space-y-4">
        {active ? (
          <ImportProgress job={active} />
        ) : (
          <>
            {last && <LastImport job={last} />}
            <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
              <label className="min-w-0 flex-1">
                <span className="mb-1 block text-sm font-medium">ListenBrainz username</span>
                <input
                  value={name}
                  onChange={(e) => setUsername(e.target.value)}
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  maxLength={64}
                  className={inputClass}
                />
              </label>
              <Button type="submit" variant="primary" disabled={!valid} busy={start.isPending}>
                {repeat ? 'Import new scrobbles' : 'Import'}
              </Button>
            </form>
          </>
        )}
        {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
      </div>
    </Card>
  )
}

export function LibreFmImportCard() {
  const status = useOtherImport('librefm')
  const start = useStartLibreFmImport()
  const [username, setUsername] = useState<string | null>(null)
  const name = username ?? status.data?.username ?? ''
  const valid = /^[^/?#\s][^/?#]{0,63}$/.test(name.trim())
  const last = status.data?.last
  const repeat = last?.status === 'succeeded' && last.username.toLowerCase() === name.trim().toLowerCase()
  return (
    <Card
      help="Copies your Libre.fm scrobbles into your listening history here. Nothing is changed on Libre.fm, and no API key is needed. Running it again only fetches scrobbles added since the last import."
      title="Import from Libre.fm"
    >
      <ImportBody status={status} error={start.error}>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (valid) start.mutate(name.trim())
          }}
          className="flex flex-wrap items-end gap-2"
        >
          <label className="min-w-0 flex-1">
            <span className="mb-1 block text-sm font-medium">Libre.fm username</span>
            <input
              value={name}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              maxLength={64}
              className={inputClass}
            />
          </label>
          <Button type="submit" variant="primary" disabled={!valid} busy={start.isPending}>
            {repeat ? 'Import new scrobbles' : 'Import'}
          </Button>
        </form>
      </ImportBody>
    </Card>
  )
}

export function MalojaImportCard() {
  const status = useOtherImport('maloja')
  const start = useStartMalojaImport()
  const [address, setAddress] = useState<string | null>(null)
  const [key, setKey] = useState('')
  const where = address ?? status.data?.username ?? ''
  const valid = where.trim().length >= 3
  return (
    <Card
      help="Copies the scrobbles on your Maloja server into your listening history here. Nothing is changed on the server. Running it again only fetches scrobbles added since the last import from it."
      title="Import from Maloja"
    >
      <ImportBody status={status} error={start.error}>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (valid) start.mutate({ address: where.trim(), key: key.trim() || null })
          }}
          className="space-y-3"
        >
          <label className="block">
            <span className="mb-1 block text-sm font-medium">The Maloja server&rsquo;s address</span>
            <input
              value={where}
              placeholder="http://maloja.local:42010"
              onChange={(e) => setAddress(e.target.value)}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
              maxLength={255}
              className={`font-mono ${inputClass}`}
            />
          </label>
          <label className="block">
            <span className="mb-1 block text-sm font-medium">
              <Help text="Only needed when the Maloja server keeps scrobbles private. Create one in Maloja’s admin pages, under API keys. Stored encrypted, only until the import is done.">
                API key (if required)
              </Help>
            </span>
            <input
              value={key}
              onChange={(e) => setKey(e.target.value)}
              type="password"
              autoComplete="off"
              spellCheck={false}
              maxLength={200}
              className={`font-mono ${inputClass}`}
            />
          </label>
          <Button type="submit" variant="primary" disabled={!valid} busy={start.isPending}>
            Import
          </Button>
        </form>
      </ImportBody>
    </Card>
  )
}

const FILES: Record<FileImport, { title: string; how: string; help: string; accept: string }> = {
  spotify: {
    title: 'Import from Spotify',
    how: 'Ask Spotify for your “Extended streaming history” (spotify.com → Account → Account privacy → Download your data). When it comes, upload the zip as it is.',
    help: 'Spotify takes a few days, up to 30, to send it. The year of “Account data” works too, without albums. Scrobbles shorter than 30 seconds are left out; scrobbles you also have from elsewhere count once.',
    accept: '.zip,.json,application/zip,application/json',
  },
  applemusic: {
    title: 'Import from Apple Music',
    how: 'Ask Apple for a copy of your data at privacy.apple.com, with “Apple Media Services information” ticked. When it comes, upload the zip as it is, or “Apple Music Play Activity.csv” from it.',
    help: 'Apple takes up to a week to send it. Scrobbles shorter than 30 seconds are left out; scrobbles you also have from elsewhere count once. Scrobbles with no artist in the file can’t be matched, so they’re left out too.',
    accept: '.zip,.csv,application/zip,text/csv',
  },
}

export function FileImportCard({ source }: { source: FileImport }) {
  const status = useOtherImport(source)
  const send = useImportFile(source)
  const about = FILES[source]
  const last = status.data?.last
  const noArtist = Number(send.data?.stats.no_artist ?? 0)
  return (
    <Card help={about.help} title={about.title}>
      <div className="space-y-4 text-sm">
        <p className="text-muted">{about.how}</p>
        {send.isPending ? (
          <p className="flex items-center gap-2" role="status">
            <Spinner small /> Reading the file…
          </p>
        ) : (
          <FilePicker accept={about.accept} label="Choose the file" onFile={(file) => send.mutate(file)} />
        )}
        {last && !send.isPending && <LastImport job={last} />}
        {noArtist > 0 && (
          <Notice tone="warn">
            {formatCount(noArtist)} {noArtist === 1 ? 'scrobble has' : 'scrobbles have'} no artist in the file, so{' '}
            {noArtist === 1 ? 'it was' : 'they were'} left out.
          </Notice>
        )}
        {send.isError && <Notice tone="error">{errorMessage(send.error)}</Notice>}
      </div>
    </Card>
  )
}

/** An import's card's body: loading, its progress while one runs, else how the last one went
 * and the form to start one. */
function ImportBody({ status, error, children }: { status: ReturnType<typeof useOtherImport>; error: Error | null; children: ReactNode }) {
  if (status.isPending) return <Spinner small />
  if (status.isError) return <Notice tone="error">{errorMessage(status.error)}</Notice>
  const { active, last } = status.data
  return (
    <div className="space-y-4">
      {active ? (
        <ImportProgress job={active} />
      ) : (
        <>
          {last && <LastImport job={last} />}
          {children}
        </>
      )}
      {error && <Notice tone="error">{errorMessage(error)}</Notice>}
    </div>
  )
}

export function ListenBrainzCard() {
  const status = useListenBrainz()
  const connect = useConnectListenBrainz()
  const disconnect = useDisconnectListenBrainz()
  const [token, setToken] = useState('')
  const valid = /^[A-Za-z0-9-]{8,128}$/.test(token.trim())

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (valid) connect.mutate(token.trim(), { onSuccess: () => setToken('') })
  }

  const s = status.data
  const tokenForm = (label: string) => (
    <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
      <label className="min-w-0 flex-1">
        <span className="mb-1 block text-sm font-medium">{label}</span>
        <input
          type="password"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          autoComplete="off"
          spellCheck={false}
          className={`${inputClass} font-mono`}
        />
      </label>
      <Button type="submit" variant="primary" disabled={!valid} busy={connect.isPending}>
        Connect
      </Button>
    </form>
  )

  return (
    <Card title="ListenBrainz">
      <div className="space-y-4">
        <p className="text-sm text-muted">
          Sends your new scrobbles to{' '}
          <a href="https://listenbrainz.org" target="_blank" rel="noreferrer" className="text-accent underline">
            ListenBrainz
          </a>{' '}
          a few minutes after they finish. If another app already sends your scrobbles to ListenBrainz, leave this off to avoid duplicates.
          Older scrobbles, imported ones from Last.fm too, can be sent once connected.
        </p>
        {status.isPending ? (
          <Spinner small />
        ) : status.isError ? (
          <Notice tone="error">{errorMessage(status.error)}</Notice>
        ) : !s?.connected ? (
          <>
            {tokenForm('User token')}
            <p className="text-xs text-muted">
              Find it at{' '}
              <a href="https://listenbrainz.org/settings/" target="_blank" rel="noreferrer" className="text-accent underline">
                listenbrainz.org/settings
              </a>
              .
            </p>
          </>
        ) : (
          <>
            <p className="text-sm">
              Connected as <span className="font-medium">{s.username}</span>. {formatCount(s.sent)}{' '}
              {s.sent === 1 ? 'scrobble' : 'scrobbles'} sent
              {s.last_submitted_at && `, the last ${formatRelative(s.last_submitted_at)}`}
              {s.pending > 0 && `; ${formatCount(s.pending)} waiting`}.
            </p>
            {s.error && <Notice tone={s.paused ? 'error' : 'warn'}>{s.error}</Notice>}
            {s.paused && tokenForm('New user token')}
            {!s.paused && <SendHistory />}
            <Button variant="ghost" busy={disconnect.isPending} onClick={() => disconnect.mutate()}>
              Disconnect
            </Button>
          </>
        )}
        {connect.isError && <Notice tone="error">{errorMessage(connect.error)}</Notice>}
        {disconnect.isError && <Notice tone="error">{errorMessage(disconnect.error)}</Notice>}
      </div>
    </Card>
  )
}

/** Send every listen (plays and imported Last.fm scrobbles) to ListenBrainz. */
function SendHistory() {
  const status = useListenBrainzSend()
  const start = useStartListenBrainzSend()
  const resume = useResumeImport()
  const active = status.data?.active
  const last = status.data?.last
  const stats = (last?.stats ?? {}) as { sent?: number; existing?: number; refused?: number }
  return (
    <div className="space-y-3 border-t border-border pt-4">
      <h3 className="text-sm font-semibold">
        <Help text="Sends every scrobble in Humpback (yours here and those imported from Last.fm, each once). Scrobbles already on ListenBrainz, including from its own Last.fm import, are skipped, so it's safe to run again later.">
          Your whole history
        </Help>
      </h3>
      {active ? (
        <SendProgress job={active} />
      ) : (
        <>
          {last?.status === 'succeeded' && (
            <p className="text-sm">
              Last run {last.finished_at && formatRelative(last.finished_at)}: {formatCount(stats.sent ?? 0)} sent,{' '}
              {formatCount(stats.existing ?? 0)} already there
              {stats.refused ? `, ${formatCount(stats.refused)} refused by ListenBrainz` : ''}.
            </p>
          )}
          {last?.status === 'failed' && (
            <Notice tone={last.stop_requested ? 'info' : 'error'}>
              Stopped {last.finished_at && formatRelative(last.finished_at)}: {last.error ?? 'unknown error'}
            </Notice>
          )}
          <div className="flex flex-wrap gap-2">
            {last?.status === 'failed' && (
              <Button busy={resume.isPending} onClick={() => resume.mutate(last.id)}>
                Resume
              </Button>
            )}
            <Button busy={start.isPending} onClick={() => start.mutate()}>
              {last ? 'Send again' : 'Send my whole history'}
            </Button>
          </div>
        </>
      )}
      {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
      {resume.isError && <Notice tone="error">{errorMessage(resume.error)}</Notice>}
    </div>
  )
}

function SendProgress({ job }: { job: Schemas['ListenImportOut'] }) {
  const { done = 0, total = 0 } = job.progress as { done?: number; total?: number }
  const pct = total ? Math.min(100, Math.round((done / total) * 100)) : null
  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex justify-between gap-3 text-sm">
        <span>{job.status === 'queued' ? 'Waiting for the background worker…' : 'Sending your history…'}</span>
        {total > 0 && (
          <span className="text-muted tabular-nums">
            {formatCount(done)} / {formatCount(total)}
          </span>
        )}
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div
          className={`h-full rounded-full bg-accent transition-[width] ${pct === null ? 'w-1/3 animate-pulse' : ''}`}
          style={pct === null ? undefined : { width: `${pct}%` }}
        />
      </div>
      <JobStop
        kind="imports"
        jobId={job.id}
        requested={job.stop_requested}
        what="sending"
        keeps="What's been sent stays on ListenBrainz. Resuming continues where it stopped."
      />
    </div>
  )
}

function ConfirmDelete({
  label,
  source,
  waiting,
  onStarted,
}: {
  label: string
  source: ListenSource | null
  waiting: boolean
  onStarted: (count: number) => void
}) {
  const remove = useDeleteListens()
  const [confirming, setConfirming] = useState(false)
  return (
    <div className="space-y-2">
      {confirming ? (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm">This can't be undone.</span>
          <Button
            variant="danger"
            busy={remove.isPending}
            onClick={() =>
              remove.mutate(source, {
                onSuccess: (data) => {
                  onStarted(data.deleting)
                  setConfirming(false)
                },
              })
            }
          >
            Yes, delete
          </Button>
          <Button variant="ghost" onClick={() => setConfirming(false)}>
            Cancel
          </Button>
        </div>
      ) : (
        <Button variant="danger" disabled={waiting} onClick={() => setConfirming(true)}>
          {label}
        </Button>
      )}
      {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
    </div>
  )
}

/** Deleting scrobbles: the worker does it, so a few hundred thousand don't time out. While it
 * runs, the buttons wait and a line says so; it carries on if you leave the page. */
export function DeleteHistoryCard() {
  const deleting = useDeletingScrobbles()
  const [count, setCount] = useState<number | null>(null)
  const waiting = deleting.data === true
  const how = count === null ? 'scrobbles' : `${formatCount(count)} ${count === 1 ? 'scrobble' : 'scrobbles'}`
  const buttons = (
    [
      ['Delete imported Last.fm scrobbles', 'lastfm'],
      ['Delete imported ListenBrainz scrobbles', 'listenbrainz'],
      ['Delete all scrobbles', null],
    ] as const
  ).map(([label, source]) => <ConfirmDelete key={label} label={label} source={source} waiting={waiting} onStarted={setCount} />)
  return (
    <Card help="Deleting only removes scrobbles from Humpback. Last.fm and ListenBrainz keep their own copies." title="Delete">
      <div className="space-y-4">
        <div className="flex flex-wrap gap-4">{buttons}</div>
        {waiting ? (
          <p className="text-sm text-muted">Deleting {how}. It carries on if you leave this page.</p>
        ) : (
          count !== null && <p className="text-sm text-muted">Deleted {how}.</p>
        )}
      </div>
    </Card>
  )
}

export function SkipsCard() {
  const me = useMe()
  const save = useSetPreferences()
  const [value, setValue] = useState<number | null>(null)
  if (me.isPending || !me.data) return null
  const saved = me.data.preferences?.skip_threshold ?? 80
  const current = value ?? saved
  const valid = Number.isInteger(current) && current >= 10 && current <= 95
  return (
    <Card
      help={`While something plays, Humpback records how far each track gets. A play counts as skipped when less than this much of the track was played and another track started straight after on the same player. Pausing, or stopping with nothing after, isn’t a skip. Used for Most skipped on History.`}
      title="Skips"
    >
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Stepper label="Skip threshold" value={current} min={10} max={95} onChange={setValue} invalid={!valid} />
          <span className="text-sm text-muted">% of the track</span>
          <Button
            variant="primary"
            disabled={!valid || current === saved}
            busy={save.isPending}
            onClick={() => save.mutate({ skip_threshold: current }, { onSuccess: () => setValue(null) })}
          >
            Save
          </Button>
        </div>
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
      </div>
    </Card>
  )
}
