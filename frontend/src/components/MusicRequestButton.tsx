import { useState } from 'react'
import type { Schemas } from '../api/client'
import { errorMessage } from '../api/client'
import { limitsText, useAskForMusic, useMyRequests } from '../api/requests'
import { Dialog } from './Dialog'
import { Tooltip } from './Tooltip'
import { Button, Notice } from './ui'
import { fieldFrame } from './looks'

export type Requestable = Pick<Schemas['RequestIn'], 'kind' | 'mbid' | 'title' | 'artist' | 'release_kind'>

const ADDED = new Set(['approved', 'downloaded', 'done'])

function RequestIcon({ add }: { add: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-4"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {add ? (
        <path d="M12 5v14M5 12h14" />
      ) : (
        <>
          <path d="M4 5h16v11H8l-4 4z" />
          <path d="M12 8v5M9.5 10.5h5" />
        </>
      )}
    </svg>
  )
}

/** Request an album or artist, or add it (someone allowed to, within their limits): a small
 * icon button, and once asked, what became of it. Nothing for someone who can't request. */
export function MusicRequestButton({ item }: { item: Requestable }) {
  const me = useMyRequests()
  const ask = useAskForMusic()
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  if (!me.data?.permission || me.data.permission.permission === 'none') return null
  const existing = me.data.requests.find(
    (r) => r.mbid === item.mbid && r.kind === item.kind && r.status !== 'declined' && r.status !== 'failed',
  )
  if (existing) {
    const added = ADDED.has(existing.status)
    return (
      <Tooltip content={added ? (existing.direct ? 'You added it' : 'Requested and approved') : 'Requested: waiting for an admin'}>
        <span
          role="img"
          tabIndex={0}
          aria-label={added ? 'Added' : 'Requested'}
          className={`inline-flex size-7 items-center justify-center rounded-full ${added ? 'bg-ok/15 text-ok' : 'bg-accent/15 text-accent'}`}
        >
          <RequestIcon add={added} />
        </span>
      </Tooltip>
    )
  }
  // Albums can be added straight away by someone allowed to (if within their limits); artists
  // are always requests.
  const adds = me.data.permission.permission === 'add' && item.kind === 'album' && me.data.lidarr
  const verb = adds ? 'Add' : 'Request'
  const left = adds ? limitsText(me.data) : null
  const result = ask.data
  return (
    <>
      <Tooltip content={adds ? 'Add' : 'Request'}>
        <Button variant="ghost" size="xs" onClick={() => setOpen(true)} aria-label={`${verb} ${item.title}`}>
          <RequestIcon add={adds} />
        </Button>
      </Tooltip>
      {open && (
        <Dialog
          title={`${verb} “${item.title}”`}
          subtitle={item.artist ?? undefined}
          onClose={() => {
            setOpen(false)
            ask.reset()
          }}
          panelClassName="w-full max-w-md"
        >
          {result ? (
            <div className="space-y-3 text-sm">
              <p>
                {result.direct
                  ? 'Added: Lidarr is looking for it now.'
                  : result.status === 'waiting'
                    ? 'Requested. An admin will decide, and you’ll get a notification.'
                    : 'Done.'}
              </p>
              <Button onClick={() => setOpen(false)}>Close</Button>
            </div>
          ) : (
            <form
              className="space-y-3 text-sm"
              onSubmit={(e) => {
                e.preventDefault()
                ask.mutate({ ...item, note: note.trim() || null })
              }}
            >
              <p className="text-muted">
                {adds
                  ? `Sent straight to Lidarr${left ? ` (you’ve added ${left})` : ''}. Beyond your limits, it becomes a request for an admin instead.`
                  : item.kind === 'artist'
                    ? 'An admin decides whether to add them, and which albums to get.'
                    : 'An admin decides; you’ll get a notification either way.'}
              </p>
              {!adds && (
                <label className="block space-y-1">
                  <span className="block font-medium">
                    A note <span className="font-normal text-muted">(optional)</span>
                  </span>
                  <textarea
                    value={note}
                    maxLength={2000}
                    rows={2}
                    onChange={(e) => setNote(e.target.value)}
                    className={`w-full ${fieldFrame} px-3 py-2`}
                  />
                </label>
              )}
              {ask.isError && <Notice tone="error">{errorMessage(ask.error)}</Notice>}
              <Button type="submit" variant="primary" busy={ask.isPending}>
                {verb}
              </Button>
            </form>
          )}
        </Dialog>
      )}
    </>
  )
}
