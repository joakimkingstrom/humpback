import { useState } from 'react'
import { useAccessSettings, useIdentities, useLinkAccess, useSetAccessSettings, useUnlinkIdentity } from '../api/accounts'
import { errorMessage, type Schemas } from '../api/client'
import { fieldClass } from './looks'
import { Button, Card, Notice, Spinner } from './ui'

/**
 * You → Account (everyone): sign-ins from outside linked to this account. Behind Cloudflare
 * Access, linking it means Access's sign-in is enough to get into Humpback.
 */
export function LinkedSignInsCard() {
  const found = useIdentities()
  const link = useLinkAccess()
  const unlink = useUnlinkIdentity()
  const now = found.data
  if (found.isError || (now && now.linked.length === 0 && !now.access)) return null
  return (
    <Card
      title="Cloudflare Access"
      help="When Humpback is behind Cloudflare Access, link your Access sign-in here and you won’t need to sign in to Humpback separately. It only works through Access: reached any other way, you sign in as usual."
    >
      <div className="space-y-3 text-sm">
        {found.isPending && <Spinner small />}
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
                  {i.kind === 'access' ? 'Cloudflare Access' : i.issuer} · linked {new Date(i.created_at).toLocaleDateString()}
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
  if (found.isError) return null
  return (
    <Card
      title="Cloudflare Access"
      help="If Humpback is behind Cloudflare Access, people who link their Access sign-in (on their Account page) get in without signing in again. Enter your team domain and the audience tag (AUD) of Humpback’s Access application, from Cloudflare One. Humpback checks each sign-in against your team’s keys."
    >
      {found.data ? <AccessForm key={`${found.data.team}|${found.data.aud}`} now={found.data} /> : <Spinner small />}
    </Card>
  )
}

function AccessForm({ now }: { now: Schemas['AccessSettingsOut'] }) {
  const set = useSetAccessSettings()
  const [team, setTeam] = useState(now.team ?? '')
  const [aud, setAud] = useState(now.aud ?? '')
  return (
    <form
      className="space-y-3 text-sm"
      onSubmit={(e) => {
        e.preventDefault()
        set.mutate({ team: team.trim() || null, aud: aud.trim() || null })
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
      {now.team &&
        (now.here ? (
          <Notice tone="info">This page came through Access as {now.here}: the settings work.</Notice>
        ) : (
          <p className="text-xs text-muted">This page didn’t come through Access, so the settings can’t be checked from here.</p>
        ))}
      {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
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
  )
}
