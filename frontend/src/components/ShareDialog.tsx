import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { errorMessage } from '../api/client'
import {
  EXPIRIES,
  makeShareLink,
  revokeShareLink,
  shareUrl,
  SHARE_KINDS,
  sharingKeys,
  useSharing,
  type Expiry,
  type MixParts,
  type ShareKind,
  type ShareLink,
} from '../api/sharing'
import { Dialog } from './Dialog'
import { Select } from './Select'
import { Tooltip } from './Tooltip'
import { Button, Notice } from './ui'

/** Share a link (as in the Play mockup): which of the app's https addresses, how long it lasts;
 * then the link to copy, the page it opens, and Revoke. An album or a song; or a mix tape or a
 * CD (`mix`: its songs and look, made from the playlist `ratingKey`). */
export function ShareDialog({
  libraryId,
  kind,
  ratingKey,
  title,
  subtitle,
  mix,
  onClose,
}: {
  libraryId: number
  kind: ShareKind
  ratingKey: number
  title: string
  subtitle?: string | null
  mix?: MixParts
  onClose: () => void
}) {
  const sharing = useSharing()
  const qc = useQueryClient()
  const links = (sharing.data?.addresses ?? []).filter((a) => a.https)
  const [address, setAddress] = useState<string | null>(null)
  const [expiry, setExpiry] = useState<NonNullable<Expiry> | null>(null)
  const [made, setMade] = useState<ShareLink | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const at = address ?? sharing.data?.address ?? links[0]?.url ?? ''
  const lasts = expiry ?? sharing.data?.expiry ?? 'never'
  const url = made ? shareUrl(at, made.token) : null
  const what = mix ? SHARE_KINDS[kind] : `${SHARE_KINDS[kind]}${subtitle ? ` by ${subtitle}` : ''}`

  return (
    <Dialog title={`Share ${title}`} subtitle={what} onClose={onClose} panelClassName="w-full max-w-lg">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          {mix
            ? 'Anyone with the link can open it and listen, without logging in, but not download it.'
            : 'Anyone with the link can listen to it, without logging in, but not download it.'}{' '}
          You can revoke it whenever you like.
        </p>
        <div className="grid grid-cols-[8rem_1fr] items-center gap-3">
          <span className="font-medium">At</span>
          <Select
            label="The address"
            value={at}
            options={links.map((a) => ({ value: a.url, label: `${a.url.replace(/^https:\/\//, '')} · ${a.source}` }))}
            onChange={setAddress}
          />
          <span className="font-medium">The link lasts</span>
          {made ? (
            <span className="text-muted">{EXPIRIES.find((e) => e.value === lasts)?.label}</span>
          ) : (
            <Select label="How long the link lasts" value={lasts} options={EXPIRIES} onChange={(v) => setExpiry(v)} />
          )}
        </div>
        {url && (
          <div className="space-y-2">
            <div className="flex items-center gap-2 rounded-lg border border-border bg-surface-2 p-1 pl-3">
              <input
                readOnly
                value={url}
                aria-label="The link"
                className="min-w-0 flex-1 bg-transparent text-sm outline-none"
                onFocus={(e) => e.currentTarget.select()}
              />
              <Tooltip content={copied ? 'Copied' : 'Copy the link'}>
                <Button
                  size="sm"
                  onClick={async () => {
                    await navigator.clipboard?.writeText(url)
                    setCopied(true)
                  }}
                >
                  {copied ? 'Copied' : 'Copy'}
                </Button>
              </Tooltip>
            </div>
            <p className="text-xs text-muted">
              It works at any of the app's https addresses (pick another above for the same link there).{' '}
              <a href={`/s/${made!.token}`} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                Open its page
              </a>
            </p>
          </div>
        )}
        {error && <Notice tone="error">{error}</Notice>}
        <div className="flex items-center gap-2 pt-1">
          {made ? (
            <>
              <Button
                variant="danger"
                busy={busy}
                onClick={async () => {
                  setBusy(true)
                  try {
                    await revokeShareLink(made.id)
                    void qc.invalidateQueries({ queryKey: ['sharing', 'links'] })
                    onClose()
                  } catch (e) {
                    setError(errorMessage(e))
                    setBusy(false)
                  }
                }}
              >
                Revoke
              </Button>
              <span className="flex-1" />
              <Button variant="primary" onClick={onClose}>
                Done
              </Button>
            </>
          ) : (
            <>
              <span className="flex-1" />
              <Button variant="ghost" onClick={onClose}>
                Cancel
              </Button>
              <Button
                variant="primary"
                busy={busy}
                disabled={!at}
                onClick={async () => {
                  setBusy(true)
                  setError(null)
                  try {
                    setMade(await makeShareLink(libraryId, kind, ratingKey, lasts, mix))
                    void qc.invalidateQueries({ queryKey: sharingKeys.links(false) })
                  } catch (e) {
                    setError(errorMessage(e))
                  }
                  setBusy(false)
                }}
              >
                Make the link
              </Button>
            </>
          )}
        </div>
      </div>
    </Dialog>
  )
}
