import { useState } from 'react'
import { useSetPassword } from '../api/accounts'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { AccountField, MIN_PASSWORD, PASSWORD_HINT } from './AccountFields'
import { Button, Card, Notice } from './ui'

/** Profile: a password to sign in with the name, without plex.tv (set, or changed). */
export function PasswordCard() {
  const { data: me } = useMe()
  const save = useSetPassword()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  if (!me) return null
  const has = me.has_password
  return (
    <Card title="Password">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(
            { current: has ? current : undefined, new: next },
            {
              onSuccess: () => {
                setCurrent('')
                setNext('')
              },
            },
          )
        }}
      >
        <p className="text-sm text-muted">
          {has
            ? `You can sign in as ${me.username} with your password.`
            : `Set a password to sign in as ${me.username} without Plex. Signing in with Plex keeps working.`}
        </p>
        {has && (
          <AccountField label="Your password now" type="password" value={current} onChange={setCurrent} autoComplete="current-password" />
        )}
        <AccountField
          label={has ? 'New password' : 'Password'}
          type="password"
          value={next}
          onChange={setNext}
          autoComplete="new-password"
          hint={PASSWORD_HINT}
        />
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        {save.isSuccess && <Notice>Saved. Where else you were signed in, you’ve been signed out.</Notice>}
        <Button type="submit" variant="primary" busy={save.isPending} disabled={next.length < MIN_PASSWORD || (has && !current)}>
          {has ? 'Change password' : 'Set password'}
        </Button>
      </form>
    </Card>
  )
}
