import { errorMessage } from '../api/client'
import { useSetTailscale, useTailscale } from '../api/tailscale'
import { Badge, Card, Notice, Spinner } from '../components/ui'

const STATES: Record<string, string> = {
  Running: 'Connected',
  NeedsLogin: 'Needs signing in',
  NeedsMachineAuth: 'Waiting for approval in the admin console',
  Starting: 'Starting',
  Stopped: 'Stopped',
}

/** Settings → Admin → Tailscale: Plekstender on the tailnet over HTTPS (Serve), and if wanted on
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
            With Tailscale, Plekstender is on your tailnet at <code>https://plekstender.&lt;your tailnet&gt;.ts.net</code>, with
            a proper HTTPS certificate (Tailscale gets and renews it; no reverse proxy needed). It runs in Tailscale’s own
            container, next to Plekstender’s:
          </p>
          <ol className="list-decimal space-y-1.5 pl-5">
            <li>
              In the tailnet’s admin console, turn on <strong>MagicDNS</strong> and <strong>HTTPS certificates</strong> (DNS
              page).
            </li>
            <li>
              Optionally, make an auth key (Settings → Keys) and set <code>TAILSCALE_AUTHKEY</code> in <code>.env</code>, so it
              signs in by itself. <code>TAILSCALE_HOSTNAME</code> changes its name (plekstender).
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
    <div className="space-y-4">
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
              {t.serve ? '' : ' (once Serve is on)'}. Plekstender lets requests from it through, and sign-in comes back to it.
            </p>
          )}
          {running && !t.https && (
            <Notice tone={t.serve ? 'error' : 'warn'}>
              {t.serve ? 'Serve can’t work yet: ' : ''}the tailnet doesn’t give this machine an HTTPS certificate. Turn on both{' '}
              <strong>MagicDNS</strong> and <strong>HTTPS certificates</strong> in the tailnet’s admin console (DNS page;{' '}
              <a href="https://tailscale.com/kb/1153/enabling-https" target="_blank" rel="noopener noreferrer" className="underline">
                Tailscale’s guide
              </a>
              ). This page notices by itself once it’s done.
            </Notice>
          )}
        </div>
      </Card>
      <Card title="Serve and Funnel">
        <div className="space-y-4 text-sm">
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-0.5" checked={t.serve} disabled={change.isPending} onChange={(e) => set(e.target.checked, false)} />
            <span>
              <span className="font-medium">Serve Plekstender on the tailnet</span>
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
              <span className="font-medium">Also on the internet (Funnel)</span>
              <span className="block text-xs text-muted">
                The same address, for anyone: people outside your tailnet can open it too.
              </span>
            </span>
          </label>
          {!t.funnel_allowed && (
            <p className="text-xs text-muted">
              Funnel needs the tailnet’s permission first: add the <code>funnel</code> attribute for this machine in the admin
              console’s access controls (
              <a href="https://tailscale.com/kb/1223/funnel" target="_blank" rel="noopener noreferrer" className="underline">
                how
              </a>
              ). Only ports 443, 8443 and 10000 can be used; Plekstender uses 443.
            </p>
          )}
          {t.funnel && (
            <Notice tone="warn">
              Plekstender’s sign-in page is on the internet now{t.url ? ` (${t.url})` : ''}. Only the Plex accounts allowed in
              Settings → Users &amp; access can sign in.
            </Notice>
          )}
          {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
        </div>
      </Card>
    </div>
  )
}
