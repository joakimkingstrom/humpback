import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useAcceptInvite, useInviteState, useResetPassword } from '../api/accounts'
import { errorMessage } from '../api/client'
import { AccountField, MIN_PASSWORD, NAME_HINT, PASSWORD_HINT, validName } from '../components/AccountFields'
import { Button, Notice, Spinner } from '../components/ui'
import { LoginShell } from './LoginPage'

/** Where an invite link leads: a new account (a name and a password), or, for a reset link,
 * a new password for the account it was made for. Either way it signs the person in. */
export function InvitePage() {
  const { token = '' } = useParams()
  const navigate = useNavigate()
  const invite = useInviteState(token)
  const accept = useAcceptInvite(token)
  const reset = useResetPassword(token)
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const done = () => navigate('/', { replace: true })

  if (invite.isPending)
    return (
      <LoginShell>
        <div className="flex justify-center">
          <Spinner small />
        </div>
      </LoginShell>
    )
  if (invite.isError)
    return (
      <LoginShell>
        <div className="space-y-4">
          <Notice tone="warn">This link has been used or has run out. Ask whoever sent it for a new one.</Notice>
          <Link to="/login" className="text-sm text-accent hover:underline">
            To the sign-in page
          </Link>
        </div>
      </LoginShell>
    )

  const resetting = invite.data.kind === 'reset'
  const busy = accept.isPending || reset.isPending
  const failed = accept.error ?? reset.error
  return (
    <LoginShell>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (resetting) reset.mutate(password, { onSuccess: done })
          else accept.mutate({ username: name, password }, { onSuccess: done })
        }}
      >
        <p className="text-left text-sm text-muted">
          {resetting
            ? `Choose a new password for ${invite.data.username ?? 'your account'}. Wherever it’s signed in now, it’s signed out.`
            : 'You’ve been invited. Choose a name and a password to make your account.'}
        </p>
        {!resetting && <AccountField label="Name" value={name} onChange={setName} autoComplete="username" hint={NAME_HINT} />}
        <AccountField
          label={resetting ? 'New password' : 'Password'}
          type="password"
          value={password}
          onChange={setPassword}
          autoComplete="new-password"
          hint={PASSWORD_HINT}
        />
        {failed && <Notice tone="error">{errorMessage(failed)}</Notice>}
        <Button
          type="submit"
          variant="primary"
          size="lg"
          className="w-full"
          busy={busy}
          disabled={password.length < MIN_PASSWORD || (!resetting && !validName(name))}
        >
          {resetting ? 'Set password and sign in' : 'Make my account'}
        </Button>
      </form>
    </LoginShell>
  )
}
