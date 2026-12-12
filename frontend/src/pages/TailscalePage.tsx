import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useSetTailscale, useTailscale, useTailscaleAction, type Tailscale } from '../api/tailscale'
import { Dialog } from '../components/Dialog'
import { Badge, Button, Card, Columns, Help, Notice, Spinner } from '../components/ui'

const STATES: Record<string, string> = {
  Running: 'Connected',
  NeedsLogin: 'Needs signing in',
  NeedsMachineAuth: 'Waiting for approval in the admin console',
  Starting: 'Starting',
  Stopped: 'Disconnected',
}

const MACHINES = 'https://login.tailscale.com/admin/machines'

/** Disconnect and connect again (no new sign-in while its key is valid), or take it off the
 * tailnet for good. */
function Connection({ t }: { t: Tailscale }) {
  const act = useTailscaleAction()
  const [removing, setRemoving] = useState(false)
  const signedIn = t.state !== 'NeedsLogin' && t.state !== null
  const off = t.disconnected || t.state === 'Stopped'
  if (!signedIn) return null
  return (
    <div className="space-y-3 border-t border-border pt-3">
      <div className="flex flex-wrap items-center gap-2">
        {off ? (
          <Button variant="primary" size="sm" busy={act.isPending && act.variables === 'connect'} onClick={() => act.mutate('connect')}>
            Connect
          </Button>
        ) : (
          <Button size="sm" busy={act.isPending && act.variables === 'disconnect'} onClick={() => act.mutate('disconnect')}>
            Disconnect
          </Button>
        )}
        <Button variant="ghost" size="sm" className="text-danger" onClick={() => setRemoving(true)}>
          Remove from your tailnet
        </Button>
      </div>
      <p className="text-xs text-muted">
        {off
          ? 'Disconnected: Humpback isn’t on your tailnet. Connect puts it back without signing in again, as long as its key hasn’t expired (180 days after signing in, unless key expiry is off for this machine in the admin console); if it has, it asks for a new sign-in.'
          : 'Disconnect takes Humpback off your tailnet but keeps it signed in, so Connect puts it back without signing in again (while its key is valid: 180 days after signing in, unless key expiry is off for this machine). It stays disconnected through restarts.'}
      </p>
      {act.isError && <Notice tone="error">{errorMessage(act.error)}</Notice>}
      {removing && (
        <Dialog title="Remove Humpback from your tailnet?" onClose={() => setRemoving(false)} panelClassName="w-full max-w-md">
          <div className="space-y-3 text-sm">
            <p>
              This signs Humpback out of Tailscale and expires its key: it leaves your tailnet, and coming back needs a new sign-in. Serve
              and Funnel stop with it.
            </p>
            <p>
              Tailscale keeps it on your tailnet’s{' '}
              <a href={MACHINES} target="_blank" rel="noopener noreferrer" className="text-accent underline">
                Machines page
              </a>{' '}
              as signed out: delete it there to remove it completely.
            </p>
            <p className="text-xs text-muted">
              With <code>TAILSCALE_AUTHKEY</code> in <code>.env</code>, a restart signs it in again: take the key out, or stop Tailscale’s
              container (<code>docker compose --profile tailscale stop tailscale</code>).
            </p>
            <div className="flex gap-2">
              <Button
                variant="danger"
                busy={act.isPending && act.variables === 'sign-out'}
                onClick={() => act.mutate('sign-out', { onSuccess: () => setRemoving(false) })}
              >
                Remove
              </Button>
              <Button variant="ghost" onClick={() => setRemoving(false)}>
                Cancel
              </Button>
            </div>
            {act.isError && <Notice tone="error">{errorMessage(act.error)}</Notice>}
          </div>
        </Dialog>
      )}
    </div>
  )
}

/** Settings → Admin → Tailscale: Humpback on the tailnet over HTTPS (Serve), and if wanted on
 * the internet (Funnel), through Tailscale's own container (the compose profile). */
export function TailscalePage() {
  const status = useTailscale()
  const change = useSetTailscale()
  if (status.isPending) return <Spinner />
  if (status.isError) return <Notice tone="error">{errorMessage(status.error)}</Notice>
  const t = status.data
  if (!t.available)
    return (
      <Card title="Tailscale isn’t running">
        <div className="space-y-3 text-sm">
          <p>
            With Tailscale, Humpback is on your tailnet at <code>https://humpback.&lt;your tailnet&gt;.ts.net</code>, with a proper HTTPS
            certificate (Tailscale gets and renews it; no reverse proxy needed). It runs in Tailscale’s own container, next to Humpback’s:
          </p>
          <ol className="list-decimal space-y-1.5 pl-5">
            <li>
              In the tailnet’s admin console, turn on <strong>MagicDNS</strong> and <strong>HTTPS certificates</strong> (DNS page).
            </li>
            <li>
              Optionally, make an auth key (Settings → Keys) and set <code>TAILSCALE_AUTHKEY</code> in <code>.env</code>, so it signs in by
              itself. <code>TAILSCALE_HOSTNAME</code> changes its name (humpback).
            </li>
            <li>
              Start it: <code>docker compose --profile tailscale up -d</code>. Then come back here.
            </li>
          </ol>
        </div>
      </Card>
    )
  const set = (serve: boolean, funnel: boolean) => change.mutate({ serve, funnel })
  const running = t.state === 'Running'
  return (
    <Columns
      left={
        <Card title="Tailscale" action={<Badge tone={running ? 'ok' : undefined}>{STATES[t.state ?? ''] ?? t.state ?? 'Unknown'}</Badge>}>
          <div className="space-y-3 text-sm">
            {t.error && <Notice tone="error">{t.error}</Notice>}
            {t.login_url && (
              <p>
                Sign this machine in to your tailnet:{' '}
                <a href={t.login_url} target="_blank" rel="noopener noreferrer" className="font-medium text-accent underline">
                  sign in with Tailscale
                </a>
                . This page updates by itself once it’s done.
              </p>
            )}
            {t.state === 'NeedsMachineAuth' && <p>Approve the machine in the tailnet’s admin console (Machines).</p>}
            {t.url && (
              <p>
                On your tailnet at{' '}
                <a href={t.url} target="_blank" rel="noopener noreferrer" className="font-medium text-accent underline">
                  {t.url}
                </a>
                {t.serve ? '' : ' (once Serve is on)'}. Humpback lets requests from it through, and sign-in comes back to it.
              </p>
            )}
            {running && !t.https && !t.disconnected && (
              <Notice tone={t.serve ? 'error' : 'warn'}>
                {t.serve ? 'Serve can’t work yet: ' : ''}the tailnet doesn’t give this machine an HTTPS certificate. Turn on both{' '}
                <strong>MagicDNS</strong> and <strong>HTTPS certificates</strong> in the tailnet’s admin console (DNS page;{' '}
                <a href="https://tailscale.com/kb/1153/enabling-https" target="_blank" rel="noopener noreferrer" className="underline">
                  Tailscale’s guide
                </a>
                ). This page notices by itself once it’s done.
              </Notice>
            )}
            <Connection t={t} />
          </div>
        </Card>
      }
      right={
        <Card title="Serve and Funnel">
          <div className="space-y-4 text-sm">
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={t.serve}
                disabled={change.isPending}
                onChange={(e) => set(e.target.checked, false)}
              />
              <span>
                <span className="font-medium">Serve Humpback on the tailnet</span>
                <span className="block text-xs text-muted">Over HTTPS, for the devices on your tailnet only.</span>
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={t.funnel}
                disabled={change.isPending || !t.serve || !t.funnel_allowed}
                onChange={(e) => set(true, e.target.checked)}
              />
              <span>
                <span className="font-medium">
                  <Help text="The same address, for anyone: people outside your tailnet can open it too.">
                    Also on the internet (Funnel)
                  </Help>
                </span>
              </span>
            </label>
            {!t.funnel_allowed && (
              <p className="text-xs text-muted">
                Funnel needs the tailnet’s permission first: add the <code>funnel</code> attribute for this machine in the admin console’s
                access controls (
                <a href="https://tailscale.com/kb/1223/funnel" target="_blank" rel="noopener noreferrer" className="underline">
                  how
                </a>
                ). Only ports 443, 8443 and 10000 can be used; Humpback uses 443.
              </p>
            )}
            {t.funnel && (
              <Notice tone="warn">
                Humpback’s sign-in page is on the internet now{t.url ? ` (${t.url})` : ''}. Only the people allowed in Settings → Users
                &amp; access can sign in.
              </Notice>
            )}
            {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
          </div>
        </Card>
      }
    />
  )
}
