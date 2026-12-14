import { useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { errorMessage } from '../api/client'
import {
  limitsText,
  useAllRequests,
  useCancelRequest,
  useDecideRequest,
  useMyRequests,
  useRequestSearch,
  type MusicRequest,
} from '../api/requests'
import { useSettled } from '../artStyles'
import { Dialog } from '../components/Dialog'
import { MusicRequestButton } from '../components/MusicRequestButton'
import { Select } from '../components/Select'
import { Badge, Button, Card, Notice, Spinner } from '../components/ui'
import { fieldClass, fieldFrame } from '../components/looks'
import { formatBytes, formatRelative } from '../format'

const KIND_NAMES: Record<string, string> = {
  album: 'Album',
  ep: 'EP',
  single: 'Single',
  live: 'Live',
  compilation: 'Compilation',
  soundtrack: 'Soundtrack',
  other: 'Other',
}

const STATUS: Record<MusicRequest['status'], { label: string; tone?: 'ok' | 'muted' | 'accent' }> = {
  waiting: { label: 'Waiting', tone: 'accent' },
  approved: { label: 'Approved', tone: 'ok' },
  downloaded: { label: 'Downloaded', tone: 'ok' },
  done: { label: 'Done', tone: 'ok' },
  declined: { label: 'Declined', tone: 'muted' },
  failed: { label: 'Couldn’t be added', tone: 'muted' },
}

const MONITOR: { value: 'future' | 'all' | 'latest' | 'none'; label: string }[] = [
  { value: 'future', label: 'Their new albums' },
  { value: 'latest', label: 'Their latest and new albums' },
  { value: 'all', label: 'All their albums' },
  { value: 'none', label: 'None yet (just the artist)' },
]

/** An album's cover (from the Cover Art Archive, through Humpback), or the first letter. */
function Cover({ request }: { request: Pick<MusicRequest, 'kind' | 'mbid' | 'title'> }) {
  const [failed, setFailed] = useState(false)
  if (request.kind === 'artist' || failed)
    return (
      <span
        aria-hidden
        className={`pop-art pop-thin flex size-12 shrink-0 items-center justify-center bg-surface-2 font-display font-bold text-muted ${request.kind === 'artist' ? 'rounded-full' : 'rounded-md'}`}
      >
        {request.title.slice(0, 1)}
      </span>
    )
  return (
    <img
      src={`/api/releases/${request.mbid}/cover`}
      alt=""
      loading="lazy"
      onError={() => setFailed(true)}
      className="pop-art pop-thin size-12 shrink-0 rounded-md bg-surface-2 object-cover"
    />
  )
}

/** "Radiohead · Album · 1997", what's known about something asked for. */
function about(r: { kind: string; artist?: string | null; release_kind?: string | null; tracks?: number | null }): string {
  return [r.artist, r.kind === 'artist' ? 'Artist' : (KIND_NAMES[r.release_kind ?? ''] ?? null), r.tracks ? `${r.tracks} tracks` : null]
    .filter(Boolean)
    .join(' · ')
}

function RequestRow({ request, children }: { request: MusicRequest; children?: ReactNode }) {
  const status = STATUS[request.status]
  return (
    <li className="flex items-start gap-3 py-3">
      <Cover request={request} />
      <div className="min-w-0 flex-1 space-y-0.5 text-sm">
        <p className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{request.title}</span>
          <Badge tone={status.tone}>{request.direct ? 'Added' : status.label}</Badge>
        </p>
        <p className="text-xs text-muted">
          {about(request)}
          {request.size_bytes ? ` · ${formatBytes(request.size_bytes)}` : ''}
          {request.user && ` · asked by ${request.user}`} · {formatRelative(request.created_at)}
          {request.decided_by && ` · ${request.status === 'declined' ? 'declined' : 'approved'} by ${request.decided_by}`}
        </p>
        {request.note && <p className="text-xs">“{request.note}”</p>}
        {request.reply && <p className={`text-xs ${request.status === 'failed' ? 'text-danger' : 'text-muted'}`}>{request.reply}</p>}
      </div>
      {children}
    </li>
  )
}

/** Search for an album or artist, to request it (or add it). */
function Search() {
  const [params] = useSearchParams()
  const [typed, setTyped] = useState(params.get('q') ?? '')
  const q = useSettled(typed.trim(), 450)
  const found = useRequestSearch(q)
  return (
    <div className="space-y-3">
      <input
        type="search"
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        placeholder="An album or an artist, e.g. OK Computer"
        aria-label="Search for music to request"
        className={`w-full ${fieldClass}`}
      />
      {found.isFetching && <Spinner small />}
      {found.isError && <Notice tone="error">{errorMessage(found.error)}</Notice>}
      {found.data && q.length >= 2 && found.data.length === 0 && <p className="text-sm text-muted">Nothing found.</p>}
      {found.data && found.data.length > 0 && (
        <ul className="divide-y divide-border" aria-label="Found">
          {found.data.map((r) => (
            <li key={`${r.kind}:${r.mbid}`} className="flex items-center gap-3 py-2">
              <Cover request={r} />
              <div className="min-w-0 flex-1 text-sm">
                <p className="truncate font-medium">{r.title}</p>
                <p className="truncate text-xs text-muted">{[about(r), r.year, r.detail].filter(Boolean).join(' · ')}</p>
              </div>
              <MusicRequestButton
                item={{
                  kind: r.kind,
                  mbid: r.mbid,
                  title: r.title,
                  artist: r.artist ?? null,
                  release_kind: (r.release_kind as never) ?? null,
                }}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** Admins: approve (an artist: with which albums) or decline (with why). */
function Decide({ request }: { request: MusicRequest }) {
  const { approve, decline } = useDecideRequest()
  const [monitor, setMonitor] = useState<(typeof MONITOR)[number]['value']>('future')
  const [declining, setDeclining] = useState(false)
  const [reason, setReason] = useState('')
  const error = approve.error ?? decline.error
  return (
    <div className="flex shrink-0 flex-col items-end gap-1.5">
      <div className="flex flex-wrap justify-end gap-1.5">
        {request.kind === 'artist' && (
          <Select size="sm" label="Which of their albums" value={monitor} onChange={setMonitor} options={MONITOR} />
        )}
        <Button size="sm" variant="primary" busy={approve.isPending} onClick={() => approve.mutate({ id: request.id, monitor })}>
          Approve
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setDeclining(true)}>
          Decline
        </Button>
      </div>
      {error && <p className="text-xs text-danger">{errorMessage(error)}</p>}
      {declining && (
        <Dialog
          title={`Decline “${request.title}”?`}
          subtitle={request.user ? `Asked by ${request.user}` : undefined}
          onClose={() => setDeclining(false)}
          panelClassName="w-full max-w-md"
        >
          <form
            className="space-y-3 text-sm"
            onSubmit={(e) => {
              e.preventDefault()
              decline.mutate({ id: request.id, reason: reason.trim() }, { onSuccess: () => setDeclining(false) })
            }}
          >
            <label className="block space-y-1">
              <span className="block font-medium">
                Reason <span className="font-normal text-muted">(shown to the person who requested it)</span>
              </span>
              <textarea
                value={reason}
                maxLength={2000}
                rows={2}
                onChange={(e) => setReason(e.target.value)}
                className={`w-full ${fieldFrame} px-3 py-2`}
              />
            </label>
            <Button type="submit" variant="danger" busy={decline.isPending}>
              Decline
            </Button>
          </form>
        </Dialog>
      )}
    </div>
  )
}

/** Library → Explore → Requests: asking for music (or adding it, within one's limits), one's
 * requests, and for admins, the ones waiting for a decision. */
export function RequestsPage() {
  const me = useMyRequests()
  const cancel = useCancelRequest()
  const admin = Boolean(me.data?.admin)
  const waiting = useAllRequests('waiting', admin)
  const decided = useAllRequests('decided', admin)
  if (me.isPending) return <Spinner />
  if (me.isError) return <Notice tone="error">{errorMessage(me.error)}</Notice>
  const m = me.data
  const permission = m.permission.permission
  if (permission === 'none') return <Notice>You don’t have permission to request music. Ask an admin for access.</Notice>
  const left = limitsText(m)
  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="space-y-5">
        <Card title={permission === 'add' ? 'Add or request music' : 'Request music'}>
          <div className="space-y-3">
            <p className="text-sm text-muted">
              {admin
                ? "Albums you choose are sent straight to Lidarr. Artists need an admin's approval first, so you can choose which of their albums to download."
                : permission === 'add'
                  ? `Albums you choose are sent straight to Lidarr${left ? `: you’ve added ${left}` : ''}. Artists, and anything beyond your limits, need an admin's approval.`
                  : 'Search for an album or artist to request it. You’ll get a notification when an admin approves or declines it.'}
              {!m.lidarr && ' Lidarr isn’t connected, so admins add requested music manually.'}
            </p>
            <Search />
          </div>
        </Card>
        <Card title="Your requests">
          {m.requests.length === 0 ? (
            <p className="text-sm text-muted">None yet.</p>
          ) : (
            <ul className="-my-3 divide-y divide-border">
              {m.requests.map((r) => (
                <RequestRow key={r.id} request={r}>
                  {r.status === 'waiting' && (
                    <Button
                      size="sm"
                      variant="ghost"
                      busy={cancel.isPending && cancel.variables === r.id}
                      onClick={() => cancel.mutate(r.id)}
                    >
                      Cancel request
                    </Button>
                  )}
                </RequestRow>
              ))}
            </ul>
          )}
        </Card>
      </div>
      {admin && (
        <div className="space-y-5">
          <Card title="Waiting for you">
            {waiting.isPending ? (
              <Spinner />
            ) : waiting.isError ? (
              <Notice tone="error">{errorMessage(waiting.error)}</Notice>
            ) : waiting.data.length === 0 ? (
              <p className="text-sm text-muted">No requests waiting.</p>
            ) : (
              <ul className="-my-3 divide-y divide-border" aria-label="Waiting">
                {waiting.data.map((r) => (
                  <RequestRow key={r.id} request={r}>
                    <Decide request={r} />
                  </RequestRow>
                ))}
              </ul>
            )}
          </Card>
          <Card title="Decided and added" collapsible="requests-decided">
            {decided.data?.length ? (
              <ul className="-my-3 divide-y divide-border">
                {decided.data.map((r) => (
                  <RequestRow key={r.id} request={r} />
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted">None yet.</p>
            )}
          </Card>
        </div>
      )}
    </div>
  )
}
