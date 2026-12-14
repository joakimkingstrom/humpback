import { useState } from 'react'
import { useAddAppPassword, useAppPasswords, useRemoveAppPassword } from '../api/accounts'
import { errorMessage } from '../api/client'
import { fieldClass } from './looks'
import { ToCopy } from './ToCopy'
import { Button, Card, Notice, Spinner } from './ui'

/** Profile: passwords for other apps, the ones that speak Subsonic (Symfonium, Feishin, …),
 * to play this Humpback's library from them. Only where there's a music folder: that's the
 * library those apps get. */
export function AppPasswordsCard() {
  const mine = useAppPasswords()
  const add = useAddAppPassword()
  const remove = useRemoveAppPassword()
  const [name, setName] = useState('')
  if (!mine.data?.available) return null
  const made = add.data?.password
  return (
    <Card
      help="Play your music in other apps that work with Subsonic or OpenSubsonic servers, such as Symfonium, Feishin, or Substreamer. Create a separate password for each app here. It isn’t your account password, and removing it only signs out that app."
      title="Other apps"
    >
      <form
        className="mb-3 flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) add.mutate(name.trim(), { onSuccess: () => setName('') })
        }}
      >
        <label className="min-w-0 flex-1 text-sm">
          <span className="mb-1 block font-medium">App name</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
            placeholder="Symfonium on my phone"
            className={`w-full ${fieldClass}`}
          />
        </label>
        <Button type="submit" variant="primary" busy={add.isPending} disabled={!name.trim()}>
          Create password
        </Button>
      </form>
      {made && (
        <div className="mb-3 space-y-2 rounded-lg border border-border bg-surface-2/60 p-3 text-sm">
          <p className="text-muted">Enter these in the app. The password is only shown once: create another if you lose it.</p>
          <ToCopy label="Server" value={window.location.origin} />
          <ToCopy label="User name" value={mine.data.username} />
          <ToCopy label="Password" value={made} />
        </div>
      )}
      {add.isError && <Notice tone="error">{errorMessage(add.error)}</Notice>}
      {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
      {mine.isPending && <Spinner small />}
      <ul className="divide-y divide-border">
        {mine.data.passwords.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
            <span className="min-w-0 flex-1">
              <span className="block font-medium">{p.name}</span>
              <span className="block text-xs text-muted">
                made {new Date(p.created_at).toLocaleDateString()}
                {p.last_used_at ? ` · last used ${new Date(p.last_used_at).toLocaleDateString()}` : ' · not used yet'}
              </span>
            </span>
            <Button variant="ghost" busy={remove.isPending && remove.variables === p.id} onClick={() => remove.mutate(p.id)}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
