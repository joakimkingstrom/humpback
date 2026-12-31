import { useState } from 'react'
import { inDesktopApp, passkeyProblem, passkeysWork, useAddPasskey, usePasskeys, useRemovePasskey } from '../api/accounts'
import { errorMessage } from '../api/client'
import { fieldClass } from './looks'
import { Button, Card, Notice, Spinner } from './ui'

/** Profile: passkeys, to sign in with a fingerprint, a face or a security key. */
export function PasskeysCard() {
  const keys = usePasskeys()
  const add = useAddPasskey()
  const remove = useRemovePasskey()
  const [name, setName] = useState('')
  const works = passkeysWork()
  const problem = add.isError ? passkeyProblem(add.error) : null
  return (
    <Card
      help={`Sign in with your fingerprint, face, or a security key instead of typing a password. A passkey works at the address it was created at (${window.location.host}), on the device or password manager that stores it.`}
      title="Passkeys"
    >
      {!works && (
        <Notice tone="warn">
          {inDesktopApp()
            ? 'The desktop app can’t use passkeys. Add them in a browser, and sign in with them there.'
            : 'This browser can’t create a passkey here. Passkeys need an up-to-date browser and an https address.'}
        </Notice>
      )}
      {works && (
        <form
          className="mb-3 flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            add.mutate(name.trim(), { onSuccess: () => setName('') })
          }}
        >
          <label className="min-w-0 flex-1 text-sm">
            <span className="mb-1 block font-medium">Name</span>
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              maxLength={60}
              placeholder="My laptop"
              className={`w-full ${fieldClass}`}
            />
          </label>
          <Button type="submit" variant="primary" busy={add.isPending}>
            Add a passkey
          </Button>
        </form>
      )}
      {problem && <Notice tone="error">{problem}</Notice>}
      {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
      {keys.isPending && <Spinner small />}
      {keys.isError && <Notice tone="error">{errorMessage(keys.error)}</Notice>}
      <ul className="divide-y divide-border">
        {keys.data?.map((k) => (
          <li key={k.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
            <span className="min-w-0 flex-1">
              <span className="block font-medium">{k.name}</span>
              <span className="block text-xs text-muted">
                {k.host} · created {new Date(k.created_at).toLocaleDateString()}
                {k.last_used_at ? ` · last used ${new Date(k.last_used_at).toLocaleDateString()}` : ' · not used yet'}
              </span>
            </span>
            <Button variant="ghost" busy={remove.isPending && remove.variables === k.id} onClick={() => remove.mutate(k.id)}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
