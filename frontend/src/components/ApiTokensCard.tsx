import { useState } from 'react'
import { useAddApiToken, useApiTokens, useRemoveApiToken } from '../api/accounts'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { fieldClass } from './looks'
import { Segmented } from './Segmented'
import { Select } from './Select'
import { ToCopy } from './ToCopy'
import { Button, Card, Help, Notice, Spinner } from './ui'

type Access = 'off' | 'read' | 'write'

/** The areas a token can be given (humpback.api_tokens.AREAS), in the app's words. */
const TOKEN_AREAS: { key: string; name: string; about: string; adminsOnly?: boolean }[] = [
  { key: 'library', name: 'Library', about: 'Artists, albums, and tracks, search, artwork, news, releases, and notifications.' },
  { key: 'playback', name: 'Playing', about: 'The player and its queue, radios, mixes, and casting.' },
  { key: 'playlists', name: 'Playlists', about: 'Playlists, their pictures, and collections.' },
  { key: 'history', name: 'Ratings and scrobbles', about: 'Ratings, scrobbles, stats, Rewind, achievements, and the rating game.' },
  { key: 'files', name: 'Tags and files', about: 'The tag editor, renames, lyrics, duplicates, merges, and metadata.' },
  { key: 'gigs', name: 'Gigs', about: 'Gigs, and the artists and places you follow for them.' },
  { key: 'requests', name: 'Requests', about: 'Music requests, and Lidarr.' },
  {
    key: 'admin',
    name: 'Server settings',
    about: 'Users, music folders, scans, the sonic analysis, and the server’s other settings. Admins only.',
    adminsOnly: true,
  },
]

const LASTS: { value: 30 | 90 | 365 | 0; label: string }[] = [
  { value: 30, label: '30 days' },
  { value: 90, label: '90 days' },
  { value: 365, label: 'A year' },
  { value: 0, label: 'Never' },
]

const day = (at: string) => new Date(at).toLocaleDateString()

/** What a token may do, in short: "Library: read · Playlists: change". */
function reach(areas: Record<string, 'read' | 'write'>): string {
  return TOKEN_AREAS.filter((a) => areas[a.key])
    .map((a) => `${a.name}: ${areas[a.key] === 'write' ? 'change' : 'read'}`)
    .join(' · ')
}

/** Settings → You → Tokens: tokens for the person's own scripts and tools that use
 * Humpback's API, each reaching only the areas chosen. */
export function ApiTokensCard() {
  const admin = Boolean(useMe().data?.is_admin)
  const mine = useApiTokens()
  const add = useAddApiToken()
  const remove = useRemoveApiToken()
  const [name, setName] = useState('')
  const [access, setAccess] = useState<Record<string, Access>>({})
  const [lasts, setLasts] = useState<30 | 90 | 365 | 0>(90)
  const areas = Object.fromEntries(Object.entries(access).filter(([, a]) => a !== 'off')) as Record<string, 'read' | 'write'>
  const ready = name.trim() !== '' && Object.keys(areas).length > 0
  const made = add.data?.token
  return (
    <Card
      title="API tokens"
      help="For your own scripts and tools that use Humpback’s API. Each token reaches only the areas you choose, and never more than your account can. Send it as the header Authorization: Bearer, then the token."
    >
      <form
        className="mb-3 space-y-3"
        onSubmit={(e) => {
          e.preventDefault()
          if (!ready) return
          add.mutate(
            { name: name.trim(), areas, expires_in_days: lasts || null },
            {
              onSuccess: () => {
                setName('')
                setAccess({})
              },
            },
          )
        }}
      >
        <label className="block text-sm">
          <span className="mb-1 block font-medium">What it’s for</span>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={80}
            placeholder="My backup script"
            className={`w-full ${fieldClass}`}
          />
        </label>
        <div className="space-y-1.5">
          {TOKEN_AREAS.filter((a) => admin || !a.adminsOnly).map((a) => (
            <div key={a.key} className="flex items-center justify-between gap-3 text-sm">
              <Help text={a.about}>{a.name}</Help>
              <Segmented<Access>
                size="sm"
                label={a.name}
                value={access[a.key] ?? 'off'}
                options={[
                  ['off', 'Off'],
                  ['read', 'Read'],
                  ['write', 'Change'],
                ]}
                tips={{ read: 'See what’s there', write: 'See it and change it' }}
                onChange={(v) => setAccess({ ...access, [a.key]: v })}
              />
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="flex items-center gap-2 text-sm">
            <span id="token-lasts">Stops working after</span>
            <Select size="sm" labelledBy="token-lasts" value={lasts} options={LASTS} onChange={setLasts} />
          </span>
          <Button type="submit" variant="primary" busy={add.isPending} disabled={!ready}>
            Create token
          </Button>
        </div>
      </form>
      {made && (
        <div className="mb-3 space-y-2 rounded-lg border border-border bg-surface-2/60 p-3 text-sm">
          <p className="text-muted">The token is only shown once: create another if you lose it.</p>
          <ToCopy label="Token" value={made} />
        </div>
      )}
      {add.isError && <Notice tone="error">{errorMessage(add.error)}</Notice>}
      {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
      {mine.isPending && <Spinner small />}
      <ul className="divide-y divide-border">
        {(mine.data ?? []).map((t) => (
          <li key={t.id} className="flex flex-wrap items-center gap-3 py-2 text-sm">
            <span className="min-w-0 flex-1">
              <span className="block font-medium">{t.name}</span>
              <span className="block text-xs text-muted">{reach(t.areas)}</span>
              <span className="block text-xs text-muted">
                <code>{t.shown}…</code> · made {day(t.created_at)}
                {t.expires_at ? ` · ends ${day(t.expires_at)}` : ' · never ends'}
                {t.last_used_at ? ` · last used ${day(t.last_used_at)}` : ' · not used yet'}
              </span>
            </span>
            <Button variant="ghost" busy={remove.isPending && remove.variables === t.id} onClick={() => remove.mutate(t.id)}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  )
}
