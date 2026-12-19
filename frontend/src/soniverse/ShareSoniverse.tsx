import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { errorMessage } from '../api/client'
import {
  changeSoniverseLink,
  makeSoniverseLink,
  revokeShareLink,
  shareUrl,
  sharingKeys,
  useShareLinks,
  useSharing,
  type Expiry,
  type ShareLink,
  type SoniverseShows,
} from '../api/sharing'
import { Dialog } from '../components/Dialog'
import { Segmented } from '../components/Segmented'
import { SwitchRow } from '../components/Switch'
import { Tooltip } from '../components/Tooltip'
import { Button, Notice } from '../components/ui'
import { formatDate } from '../format'

type Lasts = Extract<NonNullable<Expiry>, 'never' | '30' | '7'>
const LASTS: [Lasts, string][] = [
  ['never', 'Always'],
  ['30', '30 days'],
  ['7', '7 days'],
]

/** The soniverse's link (as in the mockup): what it shows besides the map, how long it works;
 * then the link to copy, what visitors see, and Stop sharing. One link a library: the one
 * that's working is shown, and what it shows can be changed without a new one. */
export function ShareSoniverse({ libraryId, onClose }: { libraryId: number; onClose: () => void }) {
  const qc = useQueryClient()
  const sharing = useSharing()
  const links = useShareLinks()
  const [made, setMade] = useState<ShareLink | null>(null)
  const [stopped, setStopped] = useState(false)
  const live = stopped ? made : (made ?? links.data?.find((l) => l.kind === 'soniverse' && l.item_key === libraryId) ?? null)
  const [shows, setShows] = useState<SoniverseShows | null>(null)
  const showing = shows ?? live?.soniverse ?? { names: true, tracks: false }
  const fallback = sharing.data?.expiry
  const [lasts, setLasts] = useState<Lasts>(fallback === '30' || fallback === '7' ? fallback : 'never')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const url = live && live.token && sharing.data?.address ? shareUrl(sharing.data.address, live.token) : null
  const refresh = () => void qc.invalidateQueries({ queryKey: sharingKeys.links(false) })

  const change = async (next: SoniverseShows) => {
    setShows(next)
    if (!live) return
    setError(null)
    try {
      setMade(await changeSoniverseLink(live.id, next))
      refresh()
    } catch (e) {
      setShows(showing)
      setError(errorMessage(e))
    }
  }
  const make = async () => {
    setBusy(true)
    setError(null)
    try {
      setMade(await makeSoniverseLink(libraryId, lasts, showing))
      setStopped(false)
      refresh()
    } catch (e) {
      setError(errorMessage(e))
    }
    setBusy(false)
  }
  const stop = async () => {
    if (!live) return
    setBusy(true)
    setError(null)
    try {
      await revokeShareLink(live.id)
      setMade(null)
      setStopped(true)
      setCopied(false)
      refresh()
    } catch (e) {
      setError(errorMessage(e))
    }
    setBusy(false)
  }

  return (
    <Dialog title="Share your soniverse" onClose={onClose} panelClassName="w-full max-w-md">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          Anyone with the link can look around: the artists, where they sit and their genres. Nothing on it plays.
        </p>
        <SwitchRow
          label="Show artist names"
          note="Off: just the dots and the genres."
          on={showing.names}
          onChange={(names) => void change({ ...showing, names })}
        />
        <SwitchRow
          label="Show how many tracks each artist has"
          on={showing.tracks}
          onChange={(tracks) => void change({ ...showing, tracks })}
        />
        <div className="flex items-center justify-between gap-3">
          <span>
            <span className="font-medium">The link works</span>
            <span className="block text-xs text-muted">
              {live
                ? live.expires_at
                  ? `Until ${formatDate(live.expires_at)}.`
                  : 'Until you stop sharing.'
                : lasts === 'never'
                  ? 'Until you stop sharing.'
                  : `For ${lasts === '7' ? 'seven' : '30'} days from now.`}
            </span>
          </span>
          {!live && <Segmented label="The link works" value={lasts} onChange={setLasts} options={LASTS} />}
        </div>
        {url && (
          <div className="flex items-center gap-2 rounded-lg border border-border bg-surface-2 p-1 pl-3">
            <input
              readOnly
              value={url}
              aria-label="The link"
              className="min-w-0 flex-1 bg-transparent text-sm outline-none"
              onFocus={(e) => e.currentTarget.select()}
            />
            <Tooltip content={copied ? 'Copied' : 'Copy the link'}>
              <button
                type="button"
                aria-label="Copy the link"
                onClick={async () => {
                  await navigator.clipboard?.writeText(url)
                  setCopied(true)
                }}
                className="grid size-8 place-items-center rounded-md text-muted hover:bg-surface hover:text-text"
              >
                <svg
                  className="size-4"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                  aria-hidden
                >
                  {copied ? (
                    <path d="m5 12 5 5 9-10" />
                  ) : (
                    <>
                      <rect x="8" y="8" width="12" height="12" rx="2.5" />
                      <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
                    </>
                  )}
                </svg>
              </button>
            </Tooltip>
          </div>
        )}
        {stopped && !live && <p className="text-muted">Stopped sharing. The old link doesn’t work any more.</p>}
        {error && <Notice tone="error">{error}</Notice>}
        <div className="flex items-center gap-2 pt-1">
          {live ? (
            <>
              {live.token && (
                <a href={`/s/${live.token}`} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                  See what visitors see
                </a>
              )}
              <span className="flex-1" />
              <Button variant="danger" busy={busy} onClick={() => void stop()}>
                Stop sharing
              </Button>
            </>
          ) : (
            <>
              <span className="flex-1" />
              <Button variant="ghost" onClick={onClose}>
                Cancel
              </Button>
              <Button variant="primary" busy={busy} disabled={links.isPending} onClick={() => void make()}>
                Make a link
              </Button>
            </>
          )}
        </div>
      </div>
    </Dialog>
  )
}
