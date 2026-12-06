import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { castKeys, saveCastSettings, useCastSettings, type Receiver } from '../api/cast'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { Segmented } from './Segmented'
import { Tooltip } from './Tooltip'
import { Button, Card, Notice } from './ui'
import { fieldFrame } from './looks'

/** Settings → Player → Casting (admins): whose Chromecast receiver the TV shows. Plekstender's
 * (at plekstender.com, nothing to set up), your own (registered with Google, the steps here), or
 * Google's (the music with Google's simple screen). */
export function CastSettings() {
  const me = useMe().data
  const cast = useCastSettings()
  const qc = useQueryClient()
  const [typed, setTyped] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  if (!me?.is_admin || !cast.data) return null
  const { receiver: chosen, own_app_id: ownId, hosted, hosted_ready: hostedReady } = cast.data
  const value = typed ?? ownId ?? ''
  const address = cast.data.receivers?.[0] ?? null
  const save = async (receiver: Receiver, appId: string | null) => {
    setError(null)
    try {
      qc.setQueryData(castKeys.settings, await saveCastSettings(receiver, appId))
      setTyped(null)
    } catch (e) {
      setError(errorMessage(e))
    }
  }
  const choose = (receiver: Receiver) => {
    // (Your own needs its ID first: the steps show, and saving it chooses it.)
    if (receiver === 'own' && !ownId) return setTyped('')
    void save(receiver, ownId)
  }
  const showing: Receiver = typed !== null && !ownId ? 'own' : chosen
  return (
    <Card title="Casting">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          In Chrome, Play can cast to a Chromecast on the same network. The receiver is what the TV shows while it plays: Plekstender’s
          shows the cover, what’s playing, and karaoke and sing-along when they’re open.
        </p>
        <Segmented<Receiver>
          label="The Chromecast’s receiver"
          value={showing}
          options={[
            ['plekstender', 'Plekstender’s'],
            ['own', 'Your own'],
            ['google', 'Google’s'],
          ]}
          onChange={choose}
        />
        {showing === 'plekstender' && (
          <div className="space-y-2 text-muted">
            <p>
              Nothing to set up: the TV loads Plekstender’s receiver from{' '}
              <span className="text-text">{hosted.replace(/^https:\/\//, '')}</span>. The music and covers still come straight from this
              Plekstender.
            </p>
            <Notice tone="info">
              It depends on that address: the Chromecast needs to reach it (on the internet), and its uptime can’t be guaranteed. If it
              isn’t, cast with Google’s receiver instead, or register your own.
            </Notice>
            {!hostedReady && (
              <Notice tone="warn">
                Plekstender’s receiver isn’t registered with Google yet: until it is, casting uses Google’s receiver.
              </Notice>
            )}
          </div>
        )}
        {showing === 'google' && (
          <p className="text-muted">
            Google’s default receiver plays the music with its own simple screen: the cover and title, no karaoke.
          </p>
        )}
        {showing === 'own' && (
          <>
            {ownId && chosen === 'own' ? (
              <Notice tone="info">Your receiver is set up (app {ownId}).</Notice>
            ) : (
              <ol className="list-decimal space-y-1.5 pl-5 text-muted">
                <li>
                  Sign in to Google’s{' '}
                  <a href="https://cast.google.com/publish" target="_blank" rel="noreferrer" className="text-accent hover:underline">
                    Cast developer console
                  </a>{' '}
                  (a one-off registration fee).
                </li>
                <li>
                  Add a new application: a <b className="text-text">Custom Receiver</b>, with this receiver address:
                  {address ? (
                    <span className="mt-1.5 flex items-center gap-2 rounded-lg border border-border bg-surface-2 p-1 pl-3">
                      <input
                        readOnly
                        value={address}
                        aria-label="The receiver’s address"
                        className="min-w-0 flex-1 bg-transparent text-text outline-none"
                        onFocus={(e) => e.currentTarget.select()}
                      />
                      <Tooltip content={copied ? 'Copied' : 'Copy the address'}>
                        <Button size="sm" onClick={() => void navigator.clipboard?.writeText(address).then(() => setCopied(true))}>
                          {copied ? 'Copied' : 'Copy'}
                        </Button>
                      </Tooltip>
                    </span>
                  ) : (
                    <Notice tone="warn">
                      It needs one of the app’s addresses to be https (APP_URL, or one in EXTRA_ORIGINS) that the Chromecast can reach.
                    </Notice>
                  )}
                </li>
                <li>
                  Until it’s published, add your Chromecast’s serial number under Devices, and restart the Chromecast once it says Ready.
                </li>
                <li>Put the application’s ID here.</li>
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
                className={`w-40 ${fieldFrame} px-3 py-2 font-mono text-sm uppercase`}
              />
              <Button
                variant="primary"
                disabled={value.length !== 8 || (value === ownId && chosen === 'own')}
                onClick={() => void save('own', value)}
              >
                Save
              </Button>
            </div>
          </>
        )}
        <p className="text-xs text-muted">
          The Chromecast fetches each track itself, from the address you opened Plekstender at (a link that works for 12 hours), so cast
          from an address it can reach: the local one, say, rather than the Tailscale one.
        </p>
        {error && <Notice tone="error">{error}</Notice>}
      </div>
    </Card>
  )
}
