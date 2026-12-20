import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { Navigate, useLocation } from 'react-router'
import { api, errorMessage, unwrap } from '../api/client'
import { useMe } from '../api/hooks'
import { Button, Notice, Spinner } from '../components/ui'
import { appSignInRequest } from '../appSignIn'
import { LoginShell } from './LoginPage'

/** Signing the desktop or iPhone app in from a browser, where passkeys and sign-in providers
 * work (backend humpback.auth.app_sign_in). Signed out, it's the usual sign-in first, back here
 * after. Signed in, the person says yes, and the code goes back to the app: the desktop app
 * listens on this computer only; the iPhone app's sign-in sheet takes it and closes, with
 * Cloudflare Access's token too when the page came through Access. On the iPhone, Not now
 * closes the sheet too (`error=declined`), with no code. */
export function AppSignInPage({ leave = (url: string) => window.location.replace(url) }: { leave?: (url: string) => void }) {
  const location = useLocation()
  const me = useMe()
  const request = appSignInRequest(location.search)
  const [gone, setGone] = useState<'app' | 'no' | null>(null)
  const yes = useMutation({
    // (The iPhone app can't use Safari's cookies, so behind Cloudflare Access it also takes
    // Access's token, to send itself.)
    mutationFn: (challenge: string) =>
      unwrap(api.POST('/api/auth/app-sign-in', { body: { challenge, access: request?.app === 'iphone' } })),
    onSuccess: ({ code, access }) => {
      if (!request) return
      setGone('app')
      const back = new URLSearchParams({ code, state: request.state })
      if (access) back.set('access', access)
      leave(`${request.back}?${back}`)
    },
  })
  if (!request)
    return (
      <LoginShell>
        <p className="text-sm text-muted">This link signs in a Humpback app. Choose Sign in in the app to get a new one.</p>
      </LoginShell>
    )
  if (me.isPending)
    return (
      <LoginShell>
        <Spinner />
      </LoginShell>
    )
  if (!me.data) return <Navigate to="/login" replace state={{ from: `${location.pathname}${location.search}` }} />
  return (
    <LoginShell>
      {gone === 'app' ? (
        <p className="text-sm">You’re signed in to the app. You can close this tab.</p>
      ) : gone === 'no' ? (
        <p className="text-sm">The app isn’t signed in. You can close this tab.</p>
      ) : (
        <div className="space-y-4">
          <p className="font-medium">{request.app === 'iphone' ? 'Sign in to the iPhone app?' : 'Sign in to the desktop app?'}</p>
          <p className="text-sm text-muted">Only say yes if you chose Sign in in the Humpback app just now.</p>
          {yes.isError && <Notice tone="error">{errorMessage(yes.error)}</Notice>}
          <Button variant="primary" size="lg" className="w-full" busy={yes.isPending} onClick={() => yes.mutate(request.challenge)}>
            Continue as {me.data.username}
          </Button>
          <Button
            variant="ghost"
            className="w-full"
            onClick={() => {
              setGone('no')
              if (request.app === 'iphone') leave(`${request.back}?${new URLSearchParams({ error: 'declined', state: request.state })}`)
            }}
          >
            Not now
          </Button>
        </div>
      )}
    </LoginShell>
  )
}
