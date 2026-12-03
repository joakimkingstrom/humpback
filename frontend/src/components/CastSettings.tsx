import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { castKeys, saveCastSettings, useCastSettings } from '../api/cast'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { Tooltip } from './Tooltip'
import { Button, Card, Notice } from './ui'

/** Settings → Common → Casting (admins): Plekstender's own Chromecast receiver, registered with
 * Google, and the steps to register it. */
export function CastSettings() {
  const me = useMe().data
  const cast = useCastSettings()
  const qc = useQueryClient()
  const [typed, setTyped] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  if (!me?.is_admin || !cast.data) return null
  const value = typed ?? cast.data.app_id ?? ''
  const receiver = cast.data.receivers?.[0] ?? null
  const save = async (appId: string | null) => {
    setError(null)
    try {
      qc.setQueryData(castKeys.settings, await saveCastSettings(appId))
      setTyped(null)
    } catch (e) {
      setError(errorMessage(e))
    }
  }
  return (
    <Card title="Casting">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          In Chrome, Play can cast to a Chromecast on the same network. Without an app of your own, Google's default receiver plays the music with its own simple
          screen. With Plekstender's receiver, the TV shows Plekstender: the cover, what's playing, and karaoke and sing-along when they're open.
        </p>
        {cast.data.app_id ? (
          <Notice tone="info">Plekstender’s receiver is set up (app {cast.data.app_id}).</Notice>
        ) : (
          <ol className="list-decimal space-y-1.5 pl-5 text-muted">
            <li>
              Sign in to Google's{' '}
              <a href="https://cast.google.com/publish" target="_blank" rel="noreferrer" className="text-accent hover:underline">
                Cast developer console
              </a>{' '}
              (a one-off registration fee).
            </li>
            <li>
              Add a new application: a <b className="text-text">Custom Receiver</b>, with this receiver address:
              {receiver ? (
                <span className="mt-1.5 flex items-center gap-2 rounded-lg border border-border bg-surface-2 p-1 pl-3">
                  <input readOnly value={receiver} aria-label="The receiver’s address" className="min-w-0 flex-1 bg-transparent text-text outline-none" onFocus={(e) => e.currentTarget.select()} />
                  <Tooltip content={copied ? 'Copied' : 'Copy the address'}>
                    <Button size="sm" onClick={() => void navigator.clipboard?.writeText(receiver).then(() => setCopied(true))}>
                      {copied ? 'Copied' : 'Copy'}
                    </Button>
                  </Tooltip>
                </span>
              ) : (
                <Notice tone="warn">It needs one of the app's addresses to be https (APP_URL, or one in EXTRA_ORIGINS) that the Chromecast can reach.</Notice>
              )}
            </li>
            <li>Until it's published, add your Chromecast's serial number under Devices, and restart the Chromecast once it says Ready.</li>
            <li>Put the application's ID here.</li>
          </ol>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={value}
            maxLength={8}
            placeholder="Application ID"
            aria-label="The Cast application’s ID"
            onChange={(e) => setTyped(e.target.value.toUpperCase().replace(/[^0-9A-F]/g, ''))}
            className="w-40 rounded-lg border border-border bg-surface-2 px-3 py-2 font-mono text-sm uppercase"
          />
          <Button variant="primary" disabled={value.length !== 8 || value === cast.data.app_id} onClick={() => void save(value)}>
            Save
          </Button>
          {cast.data.app_id && (
            <Button variant="ghost" onClick={() => void save(null)}>
              Back to Google's receiver
            </Button>
          )}
        </div>
        <p className="text-xs text-muted">
          The Chromecast fetches each track itself, from the address you opened Plekstender at (a link that works for 12 hours), so cast from an address it can reach:
          the local one, say, rather than the Tailscale one.
        </p>
        {error && <Notice tone="error">{error}</Notice>}
      </div>
    </Card>
  )
}
