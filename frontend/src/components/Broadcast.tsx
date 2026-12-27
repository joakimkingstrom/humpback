import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import {
  answerAdded,
  answerRequest,
  broadcastKey,
  changeBroadcast,
  liveUrl,
  startBroadcast,
  stopBroadcast,
  useBroadcast,
  type Broadcast,
  type BroadcastAdded,
  type BroadcastRequest,
  type BroadcastStart,
} from '../api/broadcasts'
import { ApiError, errorMessage } from '../api/client'
import { imageUrl } from '../api/library'
import { thisPlayer } from '../api/player'
import { useSharing } from '../api/sharing'
import { useOtherPlaylists, usePlaylists } from '../api/playlists'
import { formatCount } from '../format'
import { setPanel } from '../player/nowPlaying'
import { nameOf, useControlled } from '../player/playingOn'
import { qualitiesTo, type Quality } from '../player/quality'
import { Dialog } from './Dialog'
import { choiceTile, iconButton, roundButton } from './looks'
import { OnAirMark } from './OnAirMark'
import { Segmented } from './Segmented'
import { Select } from './Select'
import { Switch, SwitchRow } from './Switch'
import { Tooltip } from './Tooltip'
import { Button, Help, Notice } from './ui'

/**
 * Broadcasting what you play, in now playing: the button at the top (red while on air), the
 * dialog that starts one, and the panel's tab with the link, how many listen, what they ask for,
 * and Stop. It's
 * the player now playing shows that's broadcast: this one, or the one it controls.
 */

const MOST = [5, 10, 20, 30, 40, 50].map((n) => ({ value: n, label: String(n) }))
const SHOW_HELP = 'Listeners see the next tracks in your queue. Without it, only what’s playing.'
const MOST_HELP = 'Each listener uses some of the server’s upload.'

const AUTO_HELP =
  'When fewer than two tracks are lined up, the request with the most votes goes in the queue. Tracks a radio or a DJ picked don’t count.'
const OPEN_HELP = 'Closed, listeners see that you aren’t taking requests.'
const OPEN_ADD_HELP = 'Closed, listeners see that you aren’t taking tracks.'

const QUALITY_HELP =
  'The most that’s sent. Tracks above it are converted, and use less of the server’s upload. A change is heard from the next track.'

/** What listeners are sent, up to what the admin allows public links. */
function QualityPick({ value, onChange }: { value: Quality; onChange: (quality: Quality) => void }) {
  const options = qualitiesTo(useSharing().data?.quality ?? 'original')
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="shrink-0 font-medium">
        <Help text={QUALITY_HELP}>Quality</Help>
      </span>
      <Select<Quality>
        label="Quality"
        value={options.some((o) => o.value === value) ? value : options[0].value}
        options={options}
        onChange={onChange}
      />
    </div>
  )
}

type Can = Broadcast['can']
type Asks = { from_playlist: number | null; auto_add: boolean }

/** Where listeners may ask for tracks from (or add them from), and whether the top request goes
 * in by itself. */
function AskOptions({
  libraryId,
  can,
  value,
  onChange,
}: {
  libraryId: number
  can: Can
  value: Asks
  onChange: (change: Partial<Asks>) => void
}) {
  const from = can === 'add' ? 'They can add from' : 'They can ask from'
  const built = usePlaylists(libraryId).data ?? []
  const others = useOtherPlaylists(libraryId).data ?? []
  const lists = [
    ...built.flatMap((p) => (p.playlist_key === null ? [] : [{ value: p.playlist_key, label: p.name }])),
    ...others.map((p) => ({ value: p.key, label: p.title })),
  ].sort((a, b) => a.label.localeCompare(b.label))
  const chosen = value.from_playlist ?? 0
  return (
    <>
      <div className="flex items-center justify-between gap-3">
        <span className="shrink-0 font-medium">{from}</span>
        <Select
          label={from}
          value={chosen}
          options={[
            { value: 0, label: 'Your library' },
            ...lists,
            ...(chosen && !lists.some((l) => l.value === chosen) ? [{ value: chosen, label: 'A playlist' }] : []),
          ]}
          onChange={(key) => onChange({ from_playlist: key || null })}
        />
      </div>
      {can === 'request' && (
        <SwitchRow
          label="Add the top request automatically"
          help={AUTO_HELP}
          on={value.auto_add}
          onChange={(auto_add) => onChange({ auto_add })}
        />
      )}
    </>
  )
}

export function BroadcastButton({ libraryId, onStart }: { libraryId: number; onStart: () => void }) {
  const on = useBroadcast(libraryId, true).data
  const asked = on?.requests.length ?? 0
  const tip = on
    ? `On air · ${formatCount(on.listeners)} listening${asked ? ` · ${asked} request${asked === 1 ? '' : 's'}` : ''}`
    : 'Broadcast'
  return (
    <Tooltip content={tip}>
      <button
        type="button"
        aria-label={tip}
        onClick={() => (on ? setPanel('broadcast') : onStart())}
        className={`${roundButton} relative ${on ? 'bg-danger text-white hover:!bg-danger hover:!text-white' : 'bg-surface/50 text-muted'}`}
      >
        <OnAirMark />
        {asked > 0 && (
          <span
            aria-hidden
            className="absolute -right-1 -top-1 min-w-4.5 rounded-full bg-accent px-1 text-center text-[11px] font-bold leading-4.5 text-on-accent tabular-nums"
          >
            {asked}
          </span>
        )}
      </button>
    </Tooltip>
  )
}

/** Start one: what listeners see, how many there's room for, and how long the link lasts. */
export function BroadcastDialog({ libraryId, onClose }: { libraryId: number; onClose: () => void }) {
  const qc = useQueryClient()
  const other = useControlled()
  const [body, setBody] = useState<BroadcastStart>({
    show_queue: true,
    most: 20,
    lasts: 'stop',
    quality: 'original',
    can: 'listen',
    from_playlist: null,
    auto_add: false,
  })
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
        <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="What listeners can do">
          {(
            [
              ['listen', 'Only listen', 'They hear what you play.'],
              ['request', 'Request tracks', 'They ask and vote. You choose what goes in.'],
              ['add', 'Add tracks', 'Straight into your queue.'],
            ] as [Can, string, string][]
          ).map(([can, name, about]) => (
            <button
              key={can}
              type="button"
              role="radio"
              aria-checked={body.can === can}
              onClick={() => setBody({ ...body, can })}
              className={choiceTile(body.can === can)}
            >
              <span className="block font-semibold">{name}</span>
              <span className="text-xs text-muted">{about}</span>
            </button>
          ))}
        </div>
        {body.can !== 'listen' && (
          <AskOptions
            libraryId={libraryId}
            can={body.can}
            value={{ from_playlist: body.from_playlist ?? null, auto_add: body.auto_add }}
            onChange={(change) => setBody({ ...body, ...change })}
          />
        )}
        <SwitchRow
          label="Show what’s coming up"
          help={SHOW_HELP}
          on={body.show_queue}
          onChange={(show_queue) => setBody({ ...body, show_queue })}
        />
        <QualityPick value={body.quality} onChange={(quality) => setBody({ ...body, quality })} />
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
  const adds = cast.can === 'add'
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
      {cast.can !== 'listen' && (
        <section>
          <div className="flex items-center gap-3">
            <h3 className="flex-1 font-display text-lg font-bold">{adds ? 'Added by listeners' : 'Requests'}</h3>
            <span className="text-muted">
              <Help text={adds ? OPEN_ADD_HELP : OPEN_HELP}>{cast.requests_open ? 'Open' : 'Closed'}</Help>
            </span>
            <Switch
              label={adds ? 'Take tracks' : 'Take requests'}
              on={cast.requests_open}
              onChange={(requests_open) => void run(() => changeBroadcast(libraryId, { requests_open }))}
            />
          </div>
          {adds ? (
            cast.added?.length ? (
              <ul className="mt-2 space-y-1">
                {cast.added.map((t) => (
                  <Theirs
                    key={t.item_id}
                    libraryId={libraryId}
                    track={t}
                    answers={ADDED_ANSWERS}
                    busy={busy}
                    onAnswer={(what) => void run(() => answerAdded(libraryId, t.item_id, what))}
                  />
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-muted">Nothing coming up from listeners.</p>
            )
          ) : cast.requests.length ? (
            <ul className="mt-2 space-y-1">
              {cast.requests.map((r) => (
                <Theirs
                  key={r.id}
                  libraryId={libraryId}
                  track={r}
                  votes={r.votes}
                  answers={ANSWERS}
                  busy={busy}
                  onAnswer={(what) => void run(() => answerRequest(libraryId, r.id, what))}
                />
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-muted">No requests waiting.</p>
          )}
        </section>
      )}
      <Segmented
        label="What listeners can do"
        className="w-full"
        value={cast.can}
        options={[
          ['listen', 'Only listen'],
          ['request', 'Request'],
          ['add', 'Add tracks'],
        ]}
        onChange={(can) => void run(() => changeBroadcast(libraryId, { can }))}
      />
      {cast.can !== 'listen' && (
        <AskOptions
          libraryId={libraryId}
          can={cast.can}
          value={{ from_playlist: cast.from_playlist, auto_add: cast.auto_add }}
          onChange={(change) =>
            void run(() =>
              changeBroadcast(
                libraryId,
                'from_playlist' in change ? { from_playlist: change.from_playlist ?? 0 } : { auto_add: change.auto_add },
              ),
            )
          }
        />
      )}
      <SwitchRow
        label="Show what’s coming up"
        help={SHOW_HELP}
        on={cast.show_queue}
        onChange={(show_queue) => void run(() => changeBroadcast(libraryId, { show_queue }))}
      />
      <QualityPick value={cast.quality} onChange={(quality) => void run(() => changeBroadcast(libraryId, { quality }))} />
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

type Answer<W extends string> = { what: W; tip: string; name: (title: string) => string; d: string }
const CROSS = 'm6 6 12 12M18 6 6 18'
const NO_ENTRY = 'M12 3.5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 0 0 0-17ZM6 6l12 12'

const ANSWERS: Answer<'add' | 'remove' | 'block'>[] = [
  { what: 'add', tip: 'Add to the queue', name: (t: string) => `Add ${t} to the queue`, d: 'M12 5v14M5 12h14' },
  { what: 'remove', tip: 'Remove the request', name: (t: string) => `Remove ${t}`, d: CROSS },
  {
    what: 'block',
    tip: 'Take no more requests from whoever asked',
    name: (t: string) => `Block whoever asked for ${t}`,
    d: NO_ENTRY,
  },
]
const ADDED_ANSWERS: Answer<'remove' | 'block'>[] = [
  { what: 'remove', tip: 'Take out of the queue', name: (t) => `Take ${t} out of the queue`, d: CROSS },
  {
    what: 'block',
    tip: 'Take no more tracks from whoever added it, and take theirs out',
    name: (t) => `Block whoever added ${t}`,
    d: NO_ENTRY,
  },
]

/** A listener's track, asked for (with its `votes`) or added, and what to do with it. */
function Theirs<W extends string>({
  libraryId,
  track: r,
  votes,
  answers,
  busy,
  onAnswer,
}: {
  libraryId: number
  track: Pick<BroadcastRequest | BroadcastAdded, 'title' | 'artist' | 'thumb' | 'by'>
  votes?: number
  answers: Answer<W>[]
  busy: boolean
  onAnswer: (what: W) => void
}) {
  const src = imageUrl(libraryId, r.thumb, 96)
  return (
    <li className="flex items-center gap-2.5 py-1">
      {src ? (
        <img src={src} alt="" className="size-9 shrink-0 rounded object-cover" />
      ) : (
        <span className="size-9 shrink-0 rounded bg-surface-2" />
      )}
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{r.title}</span>
        <span className="block truncate text-xs text-muted">{[r.artist, r.by].filter(Boolean).join(' · ')}</span>
      </span>
      {votes !== undefined && (
        <Tooltip content={`${votes} vote${votes === 1 ? '' : 's'}`}>
          <span className="px-1 font-semibold text-muted tabular-nums">{votes}</span>
        </Tooltip>
      )}
      <span className="flex shrink-0">
        {answers.map(({ what, tip, name, d }) => (
          <Tooltip key={what} content={tip}>
            <button type="button" aria-label={name(r.title)} disabled={busy} onClick={() => onAnswer(what)} className={iconButton}>
              <svg
                viewBox="0 0 24 24"
                className="size-4.5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                aria-hidden
              >
                <path d={d} />
              </svg>
            </button>
          </Tooltip>
        ))}
      </span>
    </li>
  )
}
