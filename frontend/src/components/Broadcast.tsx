import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import {
  broadcastKey,
  changeBroadcast,
  liveUrl,
  startBroadcast,
  stopBroadcast,
  useBroadcast,
  type Broadcast,
  type BroadcastStart,
} from '../api/broadcasts'
import { ApiError, errorMessage } from '../api/client'
import { thisPlayer } from '../api/player'
import { formatCount } from '../format'
import { setPanel } from '../player/nowPlaying'
import { nameOf, useControlled } from '../player/playingOn'
import { Dialog } from './Dialog'
import { roundButton } from './looks'
import { OnAirMark } from './OnAirMark'
import { Segmented } from './Segmented'
import { Select } from './Select'
import { SwitchRow } from './Switch'
import { Tooltip } from './Tooltip'
import { Button, Help, Notice } from './ui'

/**
 * Broadcasting what you play, in now playing: the button at the top (red while on air), the
 * dialog that starts one, and the panel's tab with the link, how many listen, and Stop. It's
 * the player now playing shows that's broadcast: this one, or the one it controls.
 */

const MOST = [5, 10, 20, 30, 40, 50].map((n) => ({ value: n, label: String(n) }))
const SHOW_HELP = 'Listeners see the next tracks in your queue. Without it, only what’s playing.'
const MOST_HELP = 'Each listener uses some of the server’s upload.'

export function BroadcastButton({ libraryId, onStart }: { libraryId: number; onStart: () => void }) {
  const on = useBroadcast(libraryId, true).data
  const tip = on ? `On air · ${formatCount(on.listeners)} listening` : 'Broadcast'
  return (
    <Tooltip content={tip}>
      <button
        type="button"
        aria-label={tip}
        onClick={() => (on ? setPanel('broadcast') : onStart())}
        className={`${roundButton} ${on ? 'bg-danger text-white hover:!bg-danger hover:!text-white' : 'bg-surface/50 text-muted'}`}
      >
        <OnAirMark />
      </button>
    </Tooltip>
  )
}

/** Start one: what listeners see, how many there's room for, and how long the link lasts. */
export function BroadcastDialog({ libraryId, onClose }: { libraryId: number; onClose: () => void }) {
  const qc = useQueryClient()
  const other = useControlled()
  const [body, setBody] = useState<BroadcastStart>({ show_queue: true, most: 20, lasts: 'stop' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const start = async () => {
    setBusy(true)
    setError(null)
    try {
      qc.setQueryData(broadcastKey(libraryId), await startBroadcast(libraryId, body, other?.player ?? null))
      setPanel('broadcast')
      onClose()
    } catch (e) {
      setError(e instanceof ApiError && e.status === 404 ? 'Play something first, then start the broadcast.' : errorMessage(e))
      setBusy(false)
    }
  }
  return (
    <Dialog
      title="Broadcast"
      subtitle={other ? `What plays on ${nameOf(other)}` : undefined}
      onClose={onClose}
      panelClassName="w-full max-w-lg"
    >
      <div className="space-y-5 text-sm">
        <p className="text-muted">
          Anyone with the link hears what you play, as you play it. They don’t need to sign in, and can’t download anything.
        </p>
        <SwitchRow
          label="Show what’s coming up"
          help={SHOW_HELP}
          on={body.show_queue}
          onChange={(show_queue) => setBody({ ...body, show_queue })}
        />
        <div className="grid grid-cols-[1fr_auto] items-center gap-3">
          <span className="font-medium">
            <Help text={MOST_HELP}>Listeners at once, at most</Help>
          </span>
          <Select label="Listeners at once, at most" value={body.most} options={MOST} onChange={(most) => setBody({ ...body, most })} />
          <span className="font-medium">The link lasts</span>
          <Segmented
            label="The link lasts"
            value={body.lasts}
            options={[
              ['stop', 'Until I stop'],
              ['1', 'A day'],
              ['7', 'A week'],
            ]}
            onChange={(lasts) => setBody({ ...body, lasts })}
          />
        </div>
        {error && <Notice tone="error">{error}</Notice>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" busy={busy} onClick={() => void start()}>
            Start
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

/** The panel's tab. */
export function BroadcastPanel({ libraryId, onStart }: { libraryId: number; onStart: () => void }) {
  const cast = useBroadcast(libraryId, true)
  if (cast.isPending) return null
  if (cast.data) return <Mine libraryId={libraryId} cast={cast.data} />
  return (
    <div className="flex flex-col items-center gap-3 px-4 py-16 text-center text-sm">
      <OnAirMark className="size-10 text-accent" />
      <h3 className="font-display text-xl font-bold">Let others listen along</h3>
      <p className="text-muted">Send a link, and anyone who opens it hears what you play, as you play it.</p>
      <Button variant="primary" onClick={onStart}>
        Broadcast…
      </Button>
    </div>
  )
}

function Mine({ libraryId, cast }: { libraryId: number; cast: Broadcast }) {
  const qc = useQueryClient()
  const other = useControlled()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const url = liveUrl(cast.address ?? location.origin, cast.token)
  const shown = other?.player ?? thisPlayer()
  const run = async (what: () => Promise<Broadcast | null>) => {
    setBusy(true)
    setError(null)
    try {
      // (An answer on its way from before this isn't let write over it.)
      await qc.cancelQueries({ queryKey: broadcastKey(libraryId) })
      qc.setQueryData(broadcastKey(libraryId), await what())
    } catch (e) {
      setError(errorMessage(e))
    }
    setBusy(false)
  }
  return (
    <div className="space-y-5 text-sm">
      <div className="flex items-center gap-2.5">
        <span className={`size-2.5 rounded-full ${cast.on_air ? 'bg-danger' : 'bg-muted'}`} aria-hidden />
        <b className="font-semibold">{cast.on_air ? 'On air' : 'Off air'}</b>
        <span className="text-muted tabular-nums">{formatCount(cast.listeners)} listening</span>
        <span className="flex-1" />
        <Tooltip content="The link stops working">
          <Button variant="danger" size="sm" busy={busy} onClick={() => void run(() => stopBroadcast(libraryId).then(() => null))}>
            Stop
          </Button>
        </Tooltip>
      </div>
      {cast.token ? (
        <div className="flex items-center gap-2 rounded-lg border border-border bg-surface-2 p-1 pl-3">
          <input
            readOnly
            value={url}
            aria-label="The link"
            className="min-w-0 flex-1 bg-transparent outline-none"
            onFocus={(e) => e.currentTarget.select()}
          />
          <Button
            size="sm"
            onClick={async () => {
              await navigator.clipboard?.writeText(url)
              setCopied(true)
              setTimeout(() => setCopied(false), 2000)
            }}
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>
        </div>
      ) : (
        <p className="text-muted">The link can’t be shown any more. Stop, and start again for a new one.</p>
      )}
      {cast.player !== shown && (
        <div className="flex items-center gap-3 rounded-lg bg-surface-2/60 p-3">
          <span className="min-w-0 flex-1">
            {cast.player === thisPlayer()
              ? 'Listeners hear this player.'
              : `Listeners hear ${cast.client ? nameOf({ client: cast.client }) : 'another player'}.`}
          </span>
          <Button size="sm" busy={busy} onClick={() => void run(() => changeBroadcast(libraryId, { player: shown }))}>
            {other ? `Broadcast ${nameOf(other)}` : 'Broadcast from here'}
          </Button>
        </div>
      )}
      <SwitchRow
        label="Show what’s coming up"
        help={SHOW_HELP}
        on={cast.show_queue}
        onChange={(show_queue) => void run(() => changeBroadcast(libraryId, { show_queue }))}
      />
      <div className="flex items-center justify-between gap-3">
        <span className="font-medium">
          <Help text={MOST_HELP}>Listeners at once, at most</Help>
        </span>
        <Select
          label="Listeners at once, at most"
          value={cast.most}
          options={MOST.some((m) => m.value === cast.most) ? MOST : [{ value: cast.most, label: String(cast.most) }, ...MOST]}
          onChange={(most) => void run(() => changeBroadcast(libraryId, { most }))}
        />
      </div>
      {error && <Notice tone="error">{error}</Notice>}
    </div>
  )
}
