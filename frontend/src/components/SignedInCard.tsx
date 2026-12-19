import { useSignedInWhere, useSignOutThere } from '../api/accounts'
import { errorMessage } from '../api/client'
import { Badge, Button, Card, Notice, Spinner } from './ui'

/** Account: where you're signed in. Every browser and app with a session (the desktop and
 * iPhone apps too), the one in use first; the others can be signed out from here. */
export function SignedInCard() {
  const sessions = useSignedInWhere()
  const signOut = useSignOutThere()
  return (
    <Card
      title="Where you’re signed in"
      help="Every browser and app signed in to your account. Sign out of any you don’t use or don’t recognise. A sign-in also ends after a month without use."
    >
      {sessions.isPending && <Spinner small />}
      {sessions.isError && <Notice tone="error">{errorMessage(sessions.error)}</Notice>}
      {signOut.isError && <Notice tone="error">{errorMessage(signOut.error)}</Notice>}
      <ul className="divide-y divide-border">
        {sessions.data?.map((s) => (
          <li key={s.key} className="flex flex-wrap items-center gap-3 py-2 text-sm">
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-2 font-medium">
                {s.device}
                {s.current && <Badge tone="accent">This one</Badge>}
              </span>
              <span className="block text-xs text-muted">
                Signed in {new Date(s.signed_in_at).toLocaleDateString()} · last used {new Date(s.last_used_at).toLocaleDateString()}
              </span>
            </span>
            {!s.current && (
              <Button variant="ghost" busy={signOut.isPending && signOut.variables === s.key} onClick={() => signOut.mutate(s.key)}>
                Sign out
              </Button>
            )}
          </li>
        ))}
      </ul>
    </Card>
  )
}
