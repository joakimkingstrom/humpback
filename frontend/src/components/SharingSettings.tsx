import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import {
  EXPIRIES,
  revokeShareLink,
  saveSharing,
  SHARE_KINDS,
  sharingKeys,
  useShareLinks,
  useSharing,
  type ShareKind,
  type ShareLink,
  type Sharing,
} from '../api/sharing'
import { formatBytes, formatCount, formatDate, formatListeningTime, formatRelative } from '../format'
import { countryName } from '../places'
import { FlagIcon } from './Flag'
import { Tooltip } from './Tooltip'
import { Select } from './Select'
import { Card, Help, Notice, Spinner } from './ui'
import { QUALITIES, type Quality } from '../player/quality'

const BANDWIDTH: { value: number; label: string }[] = [
  { value: 0, label: 'No limit' },
  ...[100, 250, 500, 1000, 2000, 5000, 10_000, 25_000, 50_000, 100_000].map((mb) => ({
    value: mb,
    label: `${mb >= 1000 ? `${mb / 1000} GB` : `${mb} MB`} a day`,
  })),
]

/** Settings → Play → Public links: public links (an admin turns them on; everyone sees and can
 * revoke their own). */
export function SharingSettings() {
  const me = useMe().data
  const sharing = useSharing()
  if (sharing.isPending) return <Spinner />
  if (!sharing.data) return null
  if (me?.is_admin) return <AdminSharing value={sharing.data} />
  if (sharing.data.enabled) return <ShareLinksList all={false} />
  return <p className="text-sm text-muted">Public links are turned off. An admin can turn them on.</p>
}

function AdminSharing({ value }: { value: Sharing }) {
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const put = async (patch: Partial<Sharing>) => {
    const next = { ...value, ...patch }
    setError(null)
    try {
      const saved = await saveSharing({
        enabled: next.enabled,
        broadcasts: next.broadcasts,
        address: next.address,
        expiry: next.expiry,
        bandwidth_mb: next.bandwidth_mb,
        quality: next.quality,
      })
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
          <input
            type="checkbox"
            className="mt-0.5"
            checked={value.enabled}
            disabled={!value.can_enable}
            onChange={(e) => void put({ enabled: e.target.checked })}
          />
          <span>
            <span className="font-medium">
              <Help text="Links to an album or track that anyone can open and listen to (not download), without signing in.">
                Public links
              </Help>
            </span>
          </span>
        </label>
        <label className={`flex items-start gap-3 ${value.can_enable ? '' : 'opacity-60'}`}>
          <input
            type="checkbox"
            className="mt-0.5"
            checked={value.broadcasts}
            disabled={!value.can_enable}
            onChange={(e) => void put({ broadcasts: e.target.checked })}
          />
          <span className="font-medium">
            <Help text="Everyone here can start one from Now playing: a link where anyone hears what they play, as they play it, without signing in. They choose the quality, up to the one for public links.">
              Broadcasts
            </Help>
          </span>
        </label>
        {!value.can_enable && (
          <Notice tone="warn">
            None of the app’s addresses are https (APP_URL is {value.addresses[0]?.url}). Public links and broadcasts need https. Add one
            (APP_URL, the Tailscale one, or one in EXTRA_ORIGINS) to turn them on.
          </Notice>
        )}
        {error && <Notice tone="error">{error}</Notice>}
        {value.enabled && (
          <>
            <div>
              <p className="mb-1 font-medium">
                <Help text="At every https address the app has: the same link, at whichever address you share.">Where links work</Help>
              </p>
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
                <span className="block font-medium">
                  <Help text="Chosen by default. Whoever creates a link can choose another.">New links use</Help>
                </span>
              </span>
              <Select
                label="New links use"
                value={value.address ?? https[0]?.url ?? ''}
                options={https.map((a) => ({ value: a.url, label: `${a.url.replace(/^https:\/\//, '')} · ${a.source}` }))}
                onChange={(address) => void put({ address })}
              />
              <span>
                <span className="block font-medium">Links last</span>
                <span className="text-xs text-muted">The default for new links.</span>
              </span>
              <Select label="Links last" value={value.expiry} options={EXPIRIES} onChange={(expiry) => void put({ expiry })} />
              <span>
                <span className="block font-medium">
                  <Help text="Per link. An hour of CD-quality FLAC is about 600 MB.">Bandwidth</Help>
                </span>
              </span>
              <Select
                label="Bandwidth"
                value={value.bandwidth_mb ?? 0}
                options={BANDWIDTH}
                onChange={(mb) => void put({ bandwidth_mb: mb || null })}
              />
              <span>
                <span className="block font-medium">
                  <Help text="The maximum quality per link. Tracks above it are converted and use less bandwidth.">Quality</Help>
                </span>
              </span>
              <Select<Quality> label="Quality" value={value.quality} options={QUALITIES} onChange={(quality) => void put({ quality })} />
            </div>
            <ShareLinksList all />
          </>
        )}
        <p className="text-xs text-muted">
          People outside your network can only open a link at an address that reaches the app from outside (a public hostname, or Tailscale
          with Funnel turned on). Humpback isn’t responsible for what you share: it’s up to each person to know which music they’re allowed
          to share, and with whom.
        </p>
      </div>
    </Card>
  )
}

/** The links made (yours, or everyone's for an admin), each with its numbers and to revoke. */
export function ShareLinksList({ all }: { all: boolean }) {
  const links = useShareLinks(all)
  const qc = useQueryClient()
  const list = links.data ?? []
  const [error, setError] = useState<string | null>(null)
  // Gone from the list at once (back, with why, if it couldn't be revoked).
  const revoke = async (l: ShareLink) => {
    setError(null)
    const key = sharingKeys.links(all)
    const before = qc.getQueryData<ShareLink[]>(key)
    qc.setQueryData<ShareLink[]>(key, (now) => now?.filter((x) => x.id !== l.id))
    try {
      await revokeShareLink(l.id)
    } catch (e) {
      qc.setQueryData(key, before)
      setError(errorMessage(e))
    } finally {
      void qc.invalidateQueries({ queryKey: ['sharing', 'links'] })
    }
  }
  const body = (
    <>
      {error && <Notice tone="error">{error}</Notice>}
      {list.length === 0 ? (
        <p className="text-xs text-muted">
          {links.isPending ? '' : 'No links yet. Create one from an album’s or a track’s menu (Share a link).'}
        </p>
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
                  {all ? ` · ${l.by}` : ''} · {l.expires_at ? `until ${formatDate(l.expires_at)}` : 'until revoked'}
                </span>
                <LinkNumbers link={l} />
              </span>
              <button
                type="button"
                onClick={() => void revoke(l)}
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

/** How a link has done: opened (how often, by how many, from where: countries, never
 * addresses), played, listened to, and what it has sent. */
function LinkNumbers({ link: l }: { link: ShareLink }) {
  const stat = (tip: string, icon: string, text: string) => (
    <Tooltip content={tip}>
      <span className="inline-flex items-center gap-1">
        <svg
          viewBox="0 0 24 24"
          className="size-3.5"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d={icon} />
        </svg>
        {text}
      </span>
    </Tooltip>
  )
  if (l.opens === 0 && l.plays === 0) return <span className="mt-0.5 block text-xs text-muted">Not opened yet</span>
  const known = (l.countries ?? []).filter((c): c is typeof c & { code: string } => c.code !== null)
  return (
    <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
      {stat(
        `Opened ${formatCount(l.opens)} ${l.opens === 1 ? 'time' : 'times'}${l.last_opened_at ? `, last ${formatRelative(l.last_opened_at)}` : ''}`,
        'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
        formatCount(l.opens),
      )}
      {stat(
        `From ${formatCount(l.visitors)} different ${l.visitors === 1 ? 'address' : 'addresses'} (roughly, how many people)`,
        'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21c0-4 3-6 7-6s7 2 7 6M16 3.5a4 4 0 0 1 0 7.5M22 21c0-3-1.6-5-4-5.7',
        formatCount(l.visitors),
      )}
      {stat(`Played ${formatCount(l.plays)} ${l.plays === 1 ? 'time' : 'times'}`, 'M7 4.5v15l12-7.5z', formatCount(l.plays))}
      {l.listened_s > 0 &&
        stat('Listened to in all', 'M3 14v-2a9 9 0 0 1 18 0v2M3 14h4v6H3zM17 14h4v6h-4z', formatListeningTime(l.listened_s * 1000))}
      {l.bytes_sent > 0 && stat('Sent in all', 'M12 4v12M7 11l5 5 5-5M5 20h14', formatBytes(l.bytes_sent))}
      {known.length > 0 && (
        <span className="inline-flex flex-wrap items-center gap-1.5">
          {known.slice(0, 8).map((c) => (
            <Tooltip key={c.code} content={`${countryName(c.code)}: ${formatCount(c.visitors)}`}>
              <span className="inline-flex">
                <FlagIcon code={c.code} className="h-3" />
              </span>
            </Tooltip>
          ))}
          {known.length > 8 && <span>+{known.length - 8}</span>}
        </span>
      )}
    </span>
  )
}
