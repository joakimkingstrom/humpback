import { useState } from 'react'
import {
  oidcStart,
  useAccessSettings,
  useIdentities,
  useLinkAccess,
  useOidcSettings,
  useSetAccessSettings,
  useSetOidcSettings,
  useUnlinkIdentity,
} from '../api/accounts'
import { errorMessage, type Schemas } from '../api/client'
import { buttonClass, fieldClass } from './looks'
import { SwitchRow } from './Switch'
import { Tooltip } from './Tooltip'
import { useCardEdit } from './cardEditing'
import { Button, Card, Columns, EditFields, Notice, Spinner } from './ui'

/** What came back from linking with the provider (`?oidc=` on the Account page). */
function linkedNote(said: string | null, name: string | null | undefined): { tone: 'info' | 'error'; text: string } | null {
  if (said === 'linked') return { tone: 'info', text: `Linked: from now on you can sign in with ${name ?? 'your provider'}.` }
  if (said === 'taken') return { tone: 'error', text: 'That sign-in is already linked to another account here.' }
  if (said === 'failed') return { tone: 'error', text: 'Linking didn’t work. Try again.' }
  return null
}

/**
 * You → Account (everyone): sign-ins from outside linked to this account. An OpenID
 * provider set up here is linked by signing in with it from here; behind Cloudflare Access,
 * Access's sign-in is linked as it is. Either is then enough to get into Humpback.
 */
export function LinkedSignInsCard() {
  const found = useIdentities()
  const link = useLinkAccess()
  const unlink = useUnlinkIdentity()
  const now = found.data
  const [said] = useState(() => new URLSearchParams(window.location.search).get('oidc'))
  const note = linkedNote(said, now?.oidc)
  if (found.isError || (now && now.linked.length === 0 && !now.access && !now.oidc)) return null
  return (
    <Card
      title="Linked sign-ins"
      help="Sign in to Humpback with an account you already have elsewhere, as well as your password. Link it here once, while signed in. Behind Cloudflare Access, a linked Access sign-in means you don’t sign in to Humpback separately; reached any other way, you sign in as usual."
    >
      <div className="space-y-3 text-sm">
        {found.isPending && <Spinner small />}
        {note && <Notice tone={note.tone}>{note.text}</Notice>}
        {now?.oidc && !now.linked.some((i) => i.kind === 'oidc' && i.name === now.oidc) && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-0 flex-1">Sign in with {now.oidc} instead of your password.</p>
            <a href={oidcStart({ link: true })} className={buttonClass('primary')}>
              Link {now.oidc}
            </a>
          </div>
        )}
        {now?.access && (
          <div className="flex flex-wrap items-center gap-3">
            <p className="min-w-0 flex-1">
              This page came through Cloudflare Access as <span className="font-medium">{now.access}</span>.
            </p>
            <Button variant="primary" busy={link.isPending} onClick={() => link.mutate()}>
              Link to this account
            </Button>
          </div>
        )}
        {link.isError && <Notice tone="error">{errorMessage(link.error)}</Notice>}
        {unlink.isError && <Notice tone="error">{errorMessage(unlink.error)}</Notice>}
        <ul className="divide-y divide-border">
          {now?.linked.map((i) => (
            <li key={i.id} className="flex flex-wrap items-center gap-3 py-2">
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{i.email ?? 'Linked sign-in'}</span>
                <span className="block text-xs text-muted">
                  {i.name ?? (i.kind === 'access' ? 'Cloudflare Access' : i.issuer)} · linked {new Date(i.created_at).toLocaleDateString()}
                  {i.last_used_at ? ` · last used ${new Date(i.last_used_at).toLocaleDateString()}` : ' · not used yet'}
                </span>
              </span>
              <Button variant="ghost" busy={unlink.isPending && unlink.variables === i.id} onClick={() => unlink.mutate(i.id)}>
                Unlink
              </Button>
            </li>
          ))}
        </ul>
      </div>
    </Card>
  )
}

/**
 * Users & access (admins): Cloudflare Access in front, so people who link their Access
 * sign-in come in without signing in again.
 */
export function AccessSettingsCard() {
  const found = useAccessSettings()
  const edit = useCardEdit()
  if (found.isError) return null
  return (
    <Card
      title="Cloudflare Access"
      help="If Humpback is behind Cloudflare Access, people who link their Access sign-in (on their Account page) get in without signing in again. Enter your team domain and the audience tag (AUD) of Humpback’s Access application, from Cloudflare One. Humpback checks each sign-in against your team’s keys."
      editable={Boolean(found.data?.team)}
      edit={edit}
    >
      {found.data ? <AccessForm key={`${found.data.team}|${found.data.aud}`} now={found.data} onSaved={edit.fold} /> : <Spinner small />}
    </Card>
  )
}

function AccessForm({ now, onSaved }: { now: Schemas['AccessSettingsOut']; onSaved: () => void }) {
  const set = useSetAccessSettings()
  const [team, setTeam] = useState(now.team ?? '')
  const [aud, setAud] = useState(now.aud ?? '')
  return (
    <div className="space-y-3 text-sm">
      {now.team && (
        <p>
          ✓ Set up for <span className="font-medium">{now.team}</span>
          {now.from_env ? ', from .env.' : '.'}
        </p>
      )}
      {now.team &&
        (now.here ? (
          <Notice tone="info">This page came through Access as {now.here}: the settings work.</Notice>
        ) : (
          <p className="text-xs text-muted">This page didn’t come through Access, so the settings can’t be checked from here.</p>
        ))}
      <EditFields>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            set.mutate({ team: team.trim() || null, aud: aud.trim() || null }, { onSuccess: onSaved })
          }}
        >
          <label className="block">
            <span className="mb-1 block font-medium">Team domain</span>
            <input
              value={team}
              onChange={(e) => setTeam(e.target.value)}
              placeholder="myteam.cloudflareaccess.com"
              className={`w-full ${fieldClass}`}
            />
          </label>
          <label className="block">
            <span className="mb-1 block font-medium">Audience tag</span>
            <input value={aud} onChange={(e) => setAud(e.target.value)} className={`w-full ${fieldClass} font-mono`} />
          </label>
          {now.from_env && <p className="text-xs text-muted">Set in .env. Saving here overrides it.</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="primary" busy={set.isPending}>
              Save
            </Button>
            {now.team && !now.from_env && (
              <Button variant="ghost" onClick={() => set.mutate({ team: null, aud: null })}>
                Turn off
              </Button>
            )}
          </div>
        </form>
      </EditFields>
      {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
    </div>
  )
}

/** The kinds of OpenID Connect provider offered, each with the name for its button and what
 * its issuer looks like. */
export type OidcKind = { name: string; issuer: string }
const OIDC_KINDS: OidcKind[] = [
  { name: 'Authentik', issuer: 'https://auth.example.com/application/o/humpback/' },
  { name: 'Keycloak', issuer: 'https://auth.example.com/realms/myrealm' },
  { name: 'Pocket ID', issuer: 'https://id.example.com' },
  { name: '', issuer: 'https://auth.example.com' },
]

/**
 * Users & access → OIDC (admins): Cloudflare Access, and below it the OpenID Connect
 * provider once it's set up or added; "Add new OIDC provider" on the right, to add one.
 * (Humpback takes one provider: once there's one, the add card says so.)
 */
export function SignInProviders() {
  const found = useOidcSettings()
  const [added, setAdded] = useState<OidcKind | null>(null)
  // (Shown once, kept: the card doesn't vanish when it's turned off.)
  const [seen, setSeen] = useState(false)
  if (found.data?.issuer && !seen) setSeen(true)
  if (found.isPending) return <Spinner />
  const shown = Boolean(added) || seen || Boolean(found.data?.issuer)
  return (
    <Columns
      left={
        <>
          <AccessSettingsCard />
          {shown && <OidcSettingsCard kind={added} />}
        </>
      }
      right={
        <Card
          title="Add new OIDC provider"
          help="Let people sign in with an OpenID Connect provider, such as Authentik, Keycloak, or Pocket ID. Nobody gets an account this way: each person links the provider on their Account page while signed in."
        >
          {shown ? (
            <p className="text-sm text-muted">
              Humpback takes one sign-in provider at a time: to use another, change this one&rsquo;s settings.
            </p>
          ) : (
            <ul className="divide-y divide-border">
              {OIDC_KINDS.map((kind) => (
                <li key={kind.name} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <span className="font-medium">{kind.name || 'Another OpenID Connect provider'}</span>
                  <Button size="sm" onClick={() => setAdded(kind)} aria-label={`Add ${kind.name || 'another provider'}`}>
                    Add
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      }
    />
  )
}

/**
 * Users & access → OIDC (admins): an OpenID Connect provider (Authentik, Keycloak, Pocket ID
 * and the like), so people can link it on their Account page and sign in with it. `kind`: the
 * kind just added, for its name and what its issuer looks like.
 */
export function OidcSettingsCard({ kind }: { kind?: OidcKind | null }) {
  const found = useOidcSettings()
  const edit = useCardEdit()
  if (found.isError) return null
  return (
    <Card
      title={found.data?.name || kind?.name || 'Sign-in provider'}
      help="Create an application for Humpback at the provider, give it the redirect address below, and enter its issuer, client ID, and client secret here."
      editable={Boolean(found.data?.issuer)}
      edit={edit}
    >
      {found.data ? (
        <OidcForm
          key={`${found.data.issuer}|${found.data.client_id}|${found.data.name}|${found.data.auto}`}
          now={found.data}
          kind={kind}
          onSaved={edit.fold}
        />
      ) : (
        <Spinner small />
      )}
    </Card>
  )
}

function OidcForm({ now, kind, onSaved }: { now: Schemas['OidcSettingsOut']; kind?: OidcKind | null; onSaved: () => void }) {
  const set = useSetOidcSettings()
  const [name, setName] = useState(now.name ?? kind?.name ?? '')
  const [issuer, setIssuer] = useState(now.issuer ?? '')
  const [clientId, setClientId] = useState(now.client_id ?? '')
  const [secret, setSecret] = useState('')
  const [auto, setAuto] = useState(now.auto)
  return (
    <div className="space-y-3 text-sm">
      {now.issuer && (
        <div className="space-y-1">
          {/* (The issuer on one line, cut short: the whole of it in the tooltip.) */}
          <p className="flex min-w-0 gap-1">
            <span className="shrink-0">✓ Set up with</span>
            <Tooltip content={<span className="break-all">{now.issuer}</span>} className="min-w-0">
              <span tabIndex={0} className="block min-w-0 truncate font-medium">
                {now.issuer}
              </span>
            </Tooltip>
            {now.from_env && <span className="shrink-0 text-muted">(.env)</span>}
          </p>
          <p className="text-muted">People link it on their Account page.{now.auto && ' The sign-in page sends people straight to it.'}</p>
        </div>
      )}
      <EditFields>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            set.mutate(
              {
                issuer: issuer.trim() || null,
                client_id: clientId.trim() || null,
                client_secret: secret || null,
                name: name.trim() || null,
                auto,
              },
              { onSuccess: () => (setSecret(''), onSaved()) },
            )
          }}
        >
          <label className="block">
            <span className="mb-1 block font-medium">Name on the button</span>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Authentik" className={`w-full ${fieldClass}`} />
          </label>
          <label className="block">
            <span className="mb-1 block font-medium">Issuer</span>
            <input
              value={issuer}
              onChange={(e) => setIssuer(e.target.value)}
              placeholder={kind?.issuer ?? 'https://auth.example.com/application/o/humpback/'}
              className={`w-full ${fieldClass}`}
            />
          </label>
          <label className="block">
            <span className="mb-1 block font-medium">Client ID</span>
            <input value={clientId} onChange={(e) => setClientId(e.target.value)} className={`w-full ${fieldClass} font-mono`} />
          </label>
          <label className="block">
            <span className="mb-1 block font-medium">Client secret</span>
            <input
              type="password"
              value={secret}
              onChange={(e) => setSecret(e.target.value)}
              placeholder={now.has_secret ? 'Kept: leave empty to keep it' : ''}
              autoComplete="new-password"
              className={`w-full ${fieldClass} font-mono`}
            />
          </label>
          <SwitchRow
            label={`Send people straight to ${name.trim() || 'the provider'}`}
            help={
              <>
                The sign-in page goes straight to the provider, so people already signed in there are let in without a click. To sign in
                another way (if the provider is down, say), open <code>/login?local</code>. Signing out shows the sign-in page as usual.
              </>
            }
            on={auto}
            onChange={setAuto}
          />
          <div>
            <span className="mb-1 block font-medium">Redirect address</span>
            <code className="block break-all rounded bg-surface-2 px-2 py-1 text-xs">{now.redirect_uri}</code>
          </div>
          {now.from_env && <p className="text-xs text-muted">Set in .env. Saving here overrides it.</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="primary" busy={set.isPending}>
              Save
            </Button>
            {now.issuer && !now.from_env && (
              <Button variant="ghost" onClick={() => set.mutate({ issuer: null, auto: false })}>
                Turn off
              </Button>
            )}
          </div>
        </form>
      </EditFields>
      {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
    </div>
  )
}
