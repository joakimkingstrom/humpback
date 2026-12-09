import { useQuery } from '@tanstack/react-query'
import { useCallback, useEffect, useId, useState } from 'react'
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router'
import { api, errorMessage, unwrap } from '../api/client'
import { passkeyProblem, passkeysWork, useFirstAccount, useLogin, usePasskeySignIn } from '../api/accounts'
import { useMe } from '../api/hooks'
import { broadcastResult, checkPin, usePlexSignIn } from '../auth/plexSignIn'
import { AccountField, MIN_PASSWORD, NAME_HINT, PASSWORD_HINT, validName } from '../components/AccountFields'
import { Wordmark } from '../components/Layout'
import { Button, Notice, Spinner } from '../components/ui'
import { fieldFrame } from '../components/looks'
import { useTheme } from '../theme'

function safeRedirect(state: unknown): string {
  const from = (state as { from?: unknown } | null)?.from
  return typeof from === 'string' && from.startsWith('/') && !from.startsWith('//') ? from : '/'
}

export function LoginShell({ children }: { children: React.ReactNode }) {
  useTheme()
  return (
    <div className="flex min-h-dvh items-center justify-center px-4">
      <div className="w-full max-w-sm pop-card rounded-2xl border border-border bg-surface p-8 text-center">
        <div className="mb-2 flex justify-center">
          <Wordmark size="text-3xl" />
        </div>
        <p className="mb-8 text-sm text-muted">Rate, tidy, and curate your Plex music library.</p>
        {children}
      </div>
    </div>
  )
}

/** Signing in with a name and a password (an account of Plekstender's own, or a Plex one
 * that has set a password). On a new instance: making the admin's account that way, with the
 * setup code. */
function PasswordSignIn({ setupCode, onSignedIn }: { setupCode?: string; onSignedIn: () => void }) {
  const login = useLogin()
  const first = useFirstAccount()
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const making = setupCode !== undefined
  const failed = login.error ?? first.error
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        if (making) first.mutate({ username: name, password, setup_code: setupCode }, { onSuccess: onSignedIn })
        else login.mutate({ username: name, password }, { onSuccess: onSignedIn })
      }}
    >
      <AccountField label="Name" value={name} onChange={setName} autoComplete="username" hint={making ? NAME_HINT : undefined} />
      <AccountField
        label="Password"
        type="password"
        value={password}
        onChange={setPassword}
        autoComplete={making ? 'new-password' : 'current-password'}
        hint={making ? PASSWORD_HINT : undefined}
      />
      {failed && <Notice tone="error">{errorMessage(failed)}</Notice>}
      <Button
        type="submit"
        size="lg"
        className="w-full"
        busy={login.isPending || first.isPending}
        disabled={making ? !setupCode || !validName(name) || password.length < MIN_PASSWORD : !name || !password}
      >
        {making ? 'Make the admin account' : 'Sign in'}
      </Button>
    </form>
  )
}

/** Signing in with a passkey: the browser offers the ones this device has for this address. */
function PasskeySignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const signIn = usePasskeySignIn()
  const problem = signIn.isError ? passkeyProblem(signIn.error) : null
  return (
    <div className="space-y-3">
      {problem && <Notice tone="error">{problem}</Notice>}
      <Button size="lg" className="w-full" busy={signIn.isPending} onClick={() => signIn.mutate(undefined, { onSuccess: onSignedIn })}>
        Sign in with a passkey
      </Button>
    </div>
  )
}

export function LoginPage() {
  const { data: me } = useMe()
  const navigate = useNavigate()
  const location = useLocation()
  const target = safeRedirect(location.state)
  const onSignedIn = useCallback(() => navigate(target, { replace: true }), [navigate, target])
  const { state, start, cancel } = usePlexSignIn(onSignedIn)
  // A new instance: whoever signs in first becomes its admin, with the setup code from the log.
  const setup = useQuery({ queryKey: ['auth', 'setup'], queryFn: () => unwrap(api.GET('/api/auth/setup')) })
  const unclaimed = setup.data?.claimed === false
  const [code, setCode] = useState('')
  const codeId = useId()

  if (me) return <Navigate to={target} replace />

  return (
    <LoginShell>
      {state.phase === 'waiting' ? (
        <div className="space-y-4">
          <div className="flex items-center justify-center gap-3 text-sm text-muted">
            <Spinner small /> Waiting for Plex…
          </div>
          <p className="text-xs text-muted">
            {state.where === 'browser'
              ? 'Finish signing in to Plex in your browser, then come back here.'
              : 'Finish signing in in the Plex window.'}
          </p>
          <Button variant="ghost" onClick={cancel}>
            Cancel
          </Button>
        </div>
      ) : (
        <div className="space-y-4">
          {state.phase === 'denied' && <Notice tone="warn">{state.message}</Notice>}
          {state.phase === 'error' && <Notice tone="error">{state.message}</Notice>}
          {unclaimed && (
            <div className="space-y-2 text-left text-sm">
              <p className="text-muted">
                This Plekstender hasn’t been set up yet. Whoever signs in first becomes its admin, with the setup code from the web app’s
                log: run <code className="rounded bg-surface-2 px-1">docker compose logs frontend</code>, or open the frontend container’s
                log in your Docker tool.
              </p>
              <label htmlFor={codeId} className="block font-medium">
                Setup code
              </label>
              <input
                id={codeId}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="XXXX-XXXX-XXXX"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                className={`w-full ${fieldFrame} px-3 py-2 font-mono tracking-wider`}
              />
            </div>
          )}
          <Button
            variant="primary"
            size="lg"
            className="w-full"
            disabled={unclaimed && !code.trim()}
            onClick={() => void start(unclaimed ? code.trim() : undefined)}
          >
            Sign in with Plex
          </Button>
          <div className="flex items-center gap-3 text-xs text-muted">
            <span className="h-px flex-1 bg-border" />
            {unclaimed ? 'or without Plex' : 'or'}
            <span className="h-px flex-1 bg-border" />
          </div>
          <PasswordSignIn setupCode={unclaimed ? code.trim() : undefined} onSignedIn={onSignedIn} />
          {!unclaimed && passkeysWork() && <PasskeySignIn onSignedIn={onSignedIn} />}
        </div>
      )}
    </LoginShell>
  )
}

/** Plex sends the browser here after the user approves the sign-in. */
export function LoginCallbackPage() {
  const navigate = useNavigate()
  const [message, setMessage] = useState<{ tone: 'warn' | 'error'; text: string } | null>(null)
  // Signing in for the desktop app: the app finishes it, not this browser.
  const forApp = useSearchParams()[0].get('in') === 'app'

  useEffect(() => {
    if (forApp) return
    let cancelled = false
    async function finish(attempt: number) {
      try {
        const result = await checkPin()
        if (cancelled) return
        if (result.status === 'pending' && attempt < 8) {
          window.setTimeout(() => void finish(attempt + 1), 1000)
          return
        }
        broadcastResult(result)
        if (result.status === 'ok') {
          if (window.opener) {
            window.close()
          }
          navigate('/', { replace: true })
        } else if (result.status === 'denied') {
          setMessage({ tone: 'warn', text: result.detail ?? 'Access denied.' })
        } else if (window.opener) {
          // The opener window may already have finished signing in.
          window.close()
        } else {
          navigate('/login', { replace: true })
        }
      } catch (e) {
        if (!cancelled) setMessage({ tone: 'error', text: errorMessage(e) })
      }
    }
    void finish(0)
    return () => {
      cancelled = true
    }
  }, [navigate, forApp])

  if (forApp)
    return (
      <LoginShell>
        <div className="space-y-2">
          <p className="font-medium">You’re signed in to Plex.</p>
          <p className="text-sm text-muted">Go back to Plekstender’s app: it carries on from here. You can close this tab.</p>
        </div>
      </LoginShell>
    )

  return (
    <LoginShell>
      {message ? (
        <div className="space-y-4">
          <Notice tone={message.tone}>{message.text}</Notice>
          <Button onClick={() => navigate('/login', { replace: true })}>Back</Button>
        </div>
      ) : (
        <div className="flex items-center justify-center gap-3 text-sm text-muted">
          <Spinner small /> Signing you in…
        </div>
      )}
    </LoginShell>
  )
}
