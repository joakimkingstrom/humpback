import { useQuery } from '@tanstack/react-query'
import { useCallback, useEffect, useId, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router'
import { api, errorMessage, unwrap } from '../api/client'
import {
  browserSignInWorks,
  cancelBrowserSignIn,
  goToOidc,
  oidcStart,
  inDesktopApp,
  passkeyProblem,
  passkeysWork,
  useAccessSeen,
  useAccessSignIn,
  useAccessState,
  useBrowserSignIn,
  useFirstAccount,
  useLogin,
  useOidcState,
  usePasskeySignIn,
} from '../api/accounts'
import { useMe } from '../api/hooks'
import { broadcastResult, checkPin } from '../auth/plexSignIn'
import { AccountField, MIN_PASSWORD, NAME_HINT, PASSWORD_HINT, validName } from '../components/AccountFields'
import { Wordmark } from '../components/Mark'
import { Button, Notice, Spinner } from '../components/ui'
import { buttonClass, fieldFrame } from '../components/looks'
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
        <p className="mb-8 text-sm text-muted">Play, rate, tidy, and curate your music library.</p>
        {children}
      </div>
    </div>
  )
}

/** Signing in with a name and a password (an account of Humpback's own, or a Plex one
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
        {making ? 'Create the admin account' : 'Sign in'}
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

/** Behind Cloudflare Access, for someone who linked their Access sign-in: no signing in again. */
function AccessSignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const state = useAccessState()
  const signIn = useAccessSignIn()
  if (!state.data?.email) return null
  return (
    <div className="space-y-3">
      {signIn.isError && <Notice tone="error">{errorMessage(signIn.error)}</Notice>}
      <Button
        size="lg"
        variant="primary"
        className="w-full"
        busy={signIn.isPending}
        onClick={() => signIn.mutate(undefined, { onSuccess: onSignedIn })}
      >
        Continue as {state.data.email}
      </Button>
    </div>
  )
}

/** With an OpenID provider set up here: off to sign in with it, for someone who linked it. */
function OidcSignIn({ target, fromBrowser }: { target: string; fromBrowser?: () => void }) {
  const state = useOidcState()
  const [said] = useState(() => new URLSearchParams(window.location.search).get('oidc'))
  const name = state.data?.name ?? 'your provider'
  const note =
    said === 'unlinked'
      ? `That ${name} sign-in isn’t linked to an account here. Sign in another way, then link it on your Account page.`
      : said === 'failed'
        ? `Signing in with ${name} didn’t work. Try again.`
        : said === 'off'
          ? 'Signing in with a provider has been turned off.'
          : null
  return (
    <div className="space-y-3">
      {note && <Notice tone={said === 'unlinked' ? 'warn' : 'error'}>{note}</Notice>}
      {state.data?.set_up &&
        (fromBrowser ? (
          // (In the desktop app: in your browser, where the provider knows you; in the app's
          // window if that's what works.)
          <>
            <Button size="lg" className="w-full" onClick={fromBrowser}>
              Sign in with {state.data.name} in your browser
            </Button>
            <a href={oidcStart({ after: target })} className="block text-sm text-accent hover:underline">
              Sign in with {state.data.name} in this window instead
            </a>
          </>
        ) : (
          <a href={oidcStart({ after: target })} className={`w-full ${buttonClass('secondary', 'lg')}`}>
            Sign in with {state.data.name}
          </a>
        ))}
    </div>
  )
}

/** In the desktop app, while your browser's open to sign in: what to do there, and the way
 * back. Behind Cloudflare Access, the browser may ask for that first. */
function BrowserWait({ provider, target }: { provider: string | null; target: string }) {
  const seen = useAccessSeen()
  const access = useAccessState()
  const behindAccess = Boolean(seen.data || access.data?.set_up)
  return (
    <div className="space-y-4">
      <p className="flex items-center justify-center gap-3 text-sm">
        <Spinner small /> Sign in with your browser to continue.
      </p>
      {behindAccess && <p className="text-sm text-muted">Cloudflare Access may ask you to sign in there first.</p>}
      <Button variant="ghost" className="w-full" onClick={cancelBrowserSignIn}>
        Cancel
      </Button>
      {provider && (
        <a href={oidcStart({ after: target })} onClick={cancelBrowserSignIn} className="block text-sm text-accent hover:underline">
          Sign in with {provider} in this window instead
        </a>
      )}
    </div>
  )
}

export function LoginPage() {
  const { data: me, isPending: meLoading } = useMe()
  const navigate = useNavigate()
  const location = useLocation()
  const target = safeRedirect(location.state)
  const onSignedIn = useCallback(() => navigate(target, { replace: true }), [navigate, target])
  // In the desktop app: passkeys and the sign-in provider in your browser (they can't, or
  // may not, work in the app's window).
  const browser = browserSignInWorks()
  const fromBrowser = useBrowserSignIn()
  const [via, setVia] = useState<string | null>(null)
  const signInFromBrowser = (provider: string | null) => {
    setVia(provider)
    fromBrowser.mutate(undefined, { onSuccess: (me) => me && onSignedIn() })
  }
  // A new instance: whoever signs in first becomes its admin, with the setup code from the log.
  const setup = useQuery({ queryKey: ['auth', 'setup'], queryFn: () => unwrap(api.GET('/api/auth/setup')) })
  const unclaimed = setup.data?.claimed === false
  const [code, setCode] = useState('')
  const codeId = useId()
  // Set up to send people straight to the provider: off there at once. Not with ?local (the
  // other ways in, for when it's down; signing out comes here), nor back from it with
  // something to say (?oidc=), so it can't go round in circles.
  const oidc = useOidcState()
  const [params] = useSearchParams()
  const local = params.has('local') || params.has('oidc')
  const straight = !local && !browser && !meLoading && !me && !unclaimed && Boolean(oidc.data?.set_up && oidc.data.auto)
  useEffect(() => {
    if (straight) goToOidc(target)
  }, [straight, target])

  if (me) return <Navigate to={target} replace />
  // (Until the first answer only: the button below asks again as it appears.)
  if (straight || (!local && !oidc.isFetched))
    return (
      <LoginShell>
        <div className="space-y-4">
          <p className="flex items-center justify-center gap-3 text-sm text-muted">
            <Spinner small /> {straight ? `Signing in with ${oidc.data?.name}…` : 'Loading…'}
          </p>
          {straight && (
            <Link to="/login?local" replace state={location.state} className="block text-sm text-accent hover:underline">
              Sign in another way
            </Link>
          )}
        </div>
      </LoginShell>
    )

  if (fromBrowser.isPending)
    return (
      <LoginShell>
        <BrowserWait provider={via} target={target} />
      </LoginShell>
    )

  return (
    <LoginShell>
      <div className="space-y-4">
        {fromBrowser.isError && <Notice tone="error">{errorMessage(fromBrowser.error)}</Notice>}
        {unclaimed && (
          <div className="space-y-2 text-left text-sm">
            <p className="text-muted">
              This Humpback hasn’t been set up yet. To take ownership and create your account, enter the setup code from the web app’s log.{' '}
              <code className="rounded bg-surface-2 px-1">docker compose logs frontend</code>, or open the frontend container’s log in your
              Docker tool.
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
        {!unclaimed && <AccessSignIn onSignedIn={onSignedIn} />}
        {!unclaimed && (
          <OidcSignIn target={target} fromBrowser={browser ? () => signInFromBrowser(oidc.data?.name ?? 'your provider') : undefined} />
        )}
        <PasswordSignIn setupCode={unclaimed ? code.trim() : undefined} onSignedIn={onSignedIn} />
        {!unclaimed && passkeysWork() && <PasskeySignIn onSignedIn={onSignedIn} />}
        {!unclaimed && browser && (
          <Button size="lg" className="w-full" onClick={() => signInFromBrowser(null)}>
            Sign in with a passkey
          </Button>
        )}
        {!unclaimed && inDesktopApp() && !browser && (
          <p className="text-center text-xs text-muted">Passkeys work in a browser, not in the app.</p>
        )}
      </div>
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
          <p className="text-sm text-muted">Go back to Humpback’s app: it carries on from here. You can close this tab.</p>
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
