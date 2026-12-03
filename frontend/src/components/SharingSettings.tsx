import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { EXPIRIES, revokeShareLink, saveSharing, SHARE_KINDS, sharingKeys, useShareLinks, useSharing, type ShareKind, type Sharing } from '../api/sharing'
import { formatDate } from '../format'
import { Select } from './Select'
import { Card, Notice, Spinner } from './ui'
import { QUALITIES, type Quality } from '../player/quality'

const BANDWIDTH: { value: number; label: string }[] = [
  { value: 0, label: 'No limit' },
  ...[100, 250, 500, 1000, 2000, 5000, 10_000, 25_000, 50_000, 100_000].map((mb) => ({ value: mb, label: `${mb >= 1000 ? `${mb / 1000} GB` : `${mb} MB`} a day` })),
]

/** Settings → Common → Sharing: public links (an admin turns them on; everyone sees and can
 * revoke their own). */
export function SharingSettings() {
  const me = useMe().data
  const sharing = useSharing()
  if (sharing.isPending) return <Spinner />
  if (!sharing.data) return null
  if (me?.is_admin) return <AdminSharing value={sharing.data} />
  if (sharing.data.enabled) return <ShareLinksList all={false} />
  return <p className="text-sm text-muted">Public links are off: an admin can turn them on.</p>
}

function AdminSharing({ value }: { value: Sharing }) {
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const put = async (patch: Partial<Sharing>) => {
    const next = { ...value, ...patch }
    setError(null)
    try {
      const saved = await saveSharing({ enabled: next.enabled, address: next.address, expiry: next.expiry, bandwidth_mb: next.bandwidth_mb, quality: next.quality })
      qc.setQueryData(sharingKeys.settings, saved)
    } catch (e) {
      setError(errorMessage(e))
    }
  }
  const https = value.addresses.filter((a) => a.https)
  return (
    <Card title="Public links">
      <div className="space-y-4 text-sm">
        <label className={`flex items-start gap-3 ${value.can_enable ? '' : 'opacity-60'}`}>
          <input type="checkbox" className="mt-0.5" checked={value.enabled} disabled={!value.can_enable} onChange={(e) => void put({ enabled: e.target.checked })} />
          <span>
            <span className="font-medium">Public links</span>
            <span className="block text-xs text-muted">Links to an album or a track that anyone can open and listen to (not download), without logging in.</span>
          </span>
        </label>
        {!value.can_enable && (
          <Notice tone="warn">
            None of the app's addresses is https (APP_URL is {value.addresses[0]?.url}): public links need https. Give it one (APP_URL, the Tailscale one, or one in
            EXTRA_ORIGINS) and they can be turned on.
          </Notice>
        )}
        {error && <Notice tone="error">{error}</Notice>}
        {value.enabled && (
          <>
            <div>
              <p className="mb-1 font-medium">Where links work</p>
              <p className="mb-2 text-xs text-muted">At every https address the app has: the same link, at whichever address you send.</p>
              <ul className="divide-y divide-border rounded-lg border border-border">
                {value.addresses.map((a) => (
                  <li key={a.url} className={`flex items-center justify-between gap-3 px-3 py-2 ${a.https ? '' : 'text-muted'}`}>
                    <span className="min-w-0">
                      <code className="text-xs">{a.url}</code>
                      <span className="block text-xs text-muted">{a.source}</span>
                    </span>
                    <span className="shrink-0 text-xs">{a.https ? '✓ Links work here' : 'Not for links: http'}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div className="grid items-center gap-3 sm:grid-cols-[12rem_1fr]">
              <span>
                <span className="block font-medium">New links use</span>
                <span className="text-xs text-muted">Offered first; whoever makes one can pick another.</span>
              </span>
              <Select label="New links use" value={value.address ?? https[0]?.url ?? ''} options={https.map((a) => ({ value: a.url, label: `${a.url.replace(/^https:\/\//, '')} · ${a.source}` }))} onChange={(address) => void put({ address })} />
              <span>
                <span className="block font-medium">Links last</span>
                <span className="text-xs text-muted">What a new link offers first.</span>
              </span>
              <Select label="Links last" value={value.expiry} options={EXPIRIES} onChange={(expiry) => void put({ expiry })} />
              <span>
                <span className="block font-medium">Bandwidth</span>
                <span className="text-xs text-muted">Each link. An hour of CD-quality FLAC is about 600 MB.</span>
              </span>
              <Select label="Bandwidth" value={value.bandwidth_mb ?? 0} options={BANDWIDTH} onChange={(mb) => void put({ bandwidth_mb: mb || null })} />
              <span>
                <span className="block font-medium">Quality</span>
                <span className="text-xs text-muted">The most a link sends: tracks above it are converted, and use less of the bandwidth.</span>
              </span>
              <Select<Quality> label="Quality" value={value.quality} options={QUALITIES} onChange={(quality) => void put({ quality })} />
            </div>
            <ShareLinksList all />
          </>
        )}
        <p className="text-xs text-muted">
          People outside your network can only open a link at an address that reaches the app from outside (a public hostname, or Tailscale with Funnel on). Plekstender isn’t responsible for what
          you share: it’s up to each person to know which music they may share, and with whom.
        </p>
      </div>
    </Card>
  )
}

/** The links made (yours, or everyone's for an admin), each with its plays and to revoke. */
export function ShareLinksList({ all }: { all: boolean }) {
  const links = useShareLinks(all)
  const qc = useQueryClient()
  const list = links.data ?? []
  const body = (
    <>
      {list.length === 0 ? (
        <p className="text-xs text-muted">{links.isPending ? '' : 'No links yet: make one from an album’s or a track’s menu (Share a link).'}</p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border">
          {list.map((l) => (
            <li key={l.id} className="flex items-center justify-between gap-3 px-3 py-2">
              <span className="min-w-0">
                <b className="block truncate font-medium">
                  {l.subtitle ? `${l.subtitle} · ` : ''}
                  {l.title}
                </b>
                <span className="text-xs text-muted">
                  {SHARE_KINDS[l.kind as ShareKind] ?? l.kind}
                  {all ? ` · ${l.by}` : ''} · {l.plays} {l.plays === 1 ? 'play' : 'plays'} · {l.expires_at ? `until ${formatDate(l.expires_at)}` : 'until revoked'}
                </span>
              </span>
              <button
                type="button"
                onClick={async () => {
                  await revokeShareLink(l.id)
                  void qc.invalidateQueries({ queryKey: ['sharing', 'links'] })
                }}
                className="shrink-0 rounded-lg px-2.5 py-1 text-xs font-medium text-danger hover:bg-danger/10"
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      )}
    </>
  )
  return all ? (
    <div>
      <p className="mb-2 font-medium">Links</p>
      {body}
    </div>
  ) : (
    <Card title="Your public links">{body}</Card>
  )
}
