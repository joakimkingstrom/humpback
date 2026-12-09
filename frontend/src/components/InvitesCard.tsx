import { useState, type ReactNode } from 'react'
import { inviteLink, useCreateInvite, useInvites, useRemoveInvite } from '../api/accounts'
import { errorMessage } from '../api/client'
import { fieldClass } from './looks'
import { Badge, Button, Card, Notice, Spinner } from './ui'

/** A link that's just been made, to copy and send: it can't be shown again. */
export function LinkToCopy({ token, children }: { token: string; children: ReactNode }) {
  const [copied, setCopied] = useState(false)
  const link = inviteLink(token)
  return (
    <div className="mb-3 space-y-2 rounded-lg border border-border bg-surface-2/60 p-3 text-sm">
      <p className="text-muted">{children}</p>
      <div className="flex flex-wrap items-center gap-2">
        <code className="min-w-0 flex-1 break-all rounded bg-surface-2 px-2 py-1 text-xs">{link}</code>
        <Button
          onClick={() => {
            void navigator.clipboard.writeText(link).then(() => setCopied(true))
          }}
        >
          {copied ? 'Copied' : 'Copy'}
        </Button>
      </div>
    </div>
  )
}

/** Admin: invite links, for people to make an account without Plex. */
export function InvitesCard() {
  const invites = useInvites()
  const create = useCreateInvite()
  const remove = useRemoveInvite()
  const [note, setNote] = useState('')
  return (
    <Card title="Invite links" className="lg:col-span-2">
      <p className="mb-3 text-sm text-muted">
        A link lets one person make an account with a name and a password, no Plex account needed. It works once, for a week. They see this
        Plekstender’s own library; Plex servers still need a Plex sign-in.
      </p>
      <form
        className="mb-3 flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          create.mutate(note.trim(), { onSuccess: () => setNote('') })
        }}
      >
        <label className="min-w-0 flex-1 text-sm">
          <span className="mb-1 block font-medium">Who it’s for (only you see this)</span>
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={120} className={`w-full ${fieldClass}`} />
        </label>
        <Button type="submit" variant="primary" busy={create.isPending}>
          Make a link
        </Button>
      </form>
      {(create.isError || remove.isError) && <Notice tone="error">{errorMessage(create.error ?? remove.error)}</Notice>}
      {create.data?.token && <LinkToCopy token={create.data.token}>Shown only now: copy it and send it to them.</LinkToCopy>}
      {invites.isPending && <Spinner small />}
      {invites.isError && <Notice tone="error">{errorMessage(invites.error)}</Notice>}
      <ul className="divide-y divide-border">
        {invites.data?.map((i) => (
          <li key={i.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-2 font-medium">
                {i.kind === 'reset' ? `New password for ${i.username ?? 'an account'}` : i.note || 'An invite'}
                {i.kind === 'reset' && <Badge>Reset</Badge>}
              </span>
              <span className="block text-xs text-muted">Not used yet · works until {new Date(i.expires_at).toLocaleDateString()}</span>
            </span>
            <Button variant="ghost" busy={remove.isPending && remove.variables === i.id} onClick={() => remove.mutate(i.id)}>
              Take back
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
