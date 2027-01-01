import { useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { OtherPlayer } from '../api/player'
import { usePlayer } from '../player/engine'
import { useOtherPlayers } from '../player/commands'
import { control, moveMusicHere, moveMusicTo, nameOf, onNow, thisKind, thisName, useControlled } from '../player/playingOn'
import type { Offer } from '../player/carryOn'
import { CarryOn } from './CarryOn'
import { usePopover } from './popover'
import { Tooltip } from './Tooltip'
import { roundButton } from './looks'

type Kind = OtherPlayer['kind']

/** A player's icon: a browser window, a computer, a phone. */
export function PlayerIcon({ kind, className = 'size-[18px]' }: { kind: Kind; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {kind === 'phone' ? (
        <path d="M8 2h8a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM11 18h2" />
      ) : kind === 'desktop' ? (
        <path d="M4 4h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM8 20h8M12 16v4" />
      ) : (
        <path d="M4 4h16a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1ZM3 9h18M7 6.5h.01M10 6.5h.01" />
      )}
    </svg>
  )
}

/** The speaker: what "Playing on" shows. */
function SpeakerIcon({ className = 'size-[18px]' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Z" />
      <circle cx="12" cy="14" r="4" />
      <path d="M12 6h.01" />
    </svg>
  )
}

function MoveIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-4"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  )
}

/**
 * "Playing on": the speaker button (in the bar and Now Playing) and the list of your players
 * that are open, this one first. Choosing another makes the controls here its remote; its row's
 * arrow moves the music there. Controlling another, the button says which.
 *
 * With something to carry on with here (`offer`), it takes the accent colour and has it first in
 * its list. `spread` (nothing's in the bar): it's beside the button instead, in one frame.
 */
export function PlayingOnButton({
  round = false,
  offer = null,
  spread = false,
}: {
  round?: boolean
  offer?: Offer | null
  spread?: boolean
}) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const other = useControlled()
  const name = other ? nameOf(other) : null
  const beside = offer !== null && spread
  const lit = Boolean(other) || open || (offer !== null && !beside)
  const tip = name
    ? `Playing on ${name}: choose another player`
    : offer && !beside
      ? `Carry on from ${offer.name}, or play on another of your players`
      : 'Play on another of your players'
  const look = round
    ? `${roundButton} ${lit ? 'bg-accent/20 text-accent' : 'bg-surface/50 text-muted'}`
    : `flex h-9 items-center justify-center gap-1.5 rounded-full transition-colors hover:bg-surface-2 ${
        other ? 'px-2.5 text-accent' : `w-9 shrink-0 ${lit ? 'text-accent' : 'text-muted hover:text-text'}`
      }`
  const speaker = (
    <>
      <Tooltip content={tip}>
        <button
          ref={button}
          type="button"
          aria-label={name ? `Playing on ${name}` : 'Playing on'}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className={look}
        >
          {other ? <PlayerIcon kind={other.kind} /> : <SpeakerIcon />}
          {other && !round && <span className="max-w-48 truncate text-xs font-semibold">Playing on {name}</span>}
        </button>
      </Tooltip>
      {open && <PlayersList anchor={button} offer={beside ? null : offer} onClose={() => setOpen(false)} />}
    </>
  )
  if (!beside) return speaker
  return (
    <div className="flex min-w-0 items-center gap-1 rounded-xl border border-border bg-surface-2/60 p-1.5">
      {speaker}
      <CarryOn offer={offer} />
    </div>
  )
}

function PlayersList({
  anchor,
  offer,
  onClose,
}: {
  anchor: React.RefObject<HTMLButtonElement | null>
  offer: Offer | null
  onClose: () => void
}) {
  const box = usePopover(anchor, onClose)
  const own = usePlayer()
  const others = useOtherPlayers().filter((p) => p.there)
  const other = useControlled()
  const ownItem = own.items[own.index] ?? null
  const hasMusic = ownItem !== null && own.queueId !== null
  const row = (on: boolean) =>
    `flex min-w-0 flex-1 items-center gap-3 rounded-lg px-2 py-2 text-left hover:bg-surface-2 ${on ? 'text-accent' : 'text-text'}`
  const move = 'flex size-8 shrink-0 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text'
  return createPortal(
    <div
      ref={box}
      tabIndex={-1}
      role="menu"
      aria-label="Playing on"
      style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
      className="z-50 max-h-[70vh] w-[340px] overflow-y-auto rounded-xl border border-border glass bg-surface p-2 text-text shadow-2xl"
    >
      {offer && (
        <div className="mb-1 flex border-b border-border p-2 pr-0 pb-3">
          <CarryOn offer={offer} wide onDone={onClose} />
        </div>
      )}
      <p className="px-2 pb-1 pt-1 text-[13px] font-semibold text-muted">Playing on</p>
      <div className="flex items-center gap-1">
        <button
          type="button"
          role="menuitemradio"
          aria-checked={!other}
          onClick={() => {
            control(null)
            onClose()
          }}
          className={row(!other)}
        >
          <PlayerIcon kind={thisKind()} className="size-5 shrink-0" />
          <span className="min-w-0">
            <span className="block truncate text-sm font-semibold">{thisName()}</span>
            <span className="block truncate text-xs text-muted">
              {onNow(ownItem && { ...ownItem, playing: own.status === 'playing' || own.status === 'loading' })}
            </span>
          </span>
        </button>
        {other?.queue_id != null && other.item_id != null && (
          <Tooltip content="Move the music here">
            <button
              type="button"
              aria-label="Move the music here"
              onClick={() => {
                onClose()
                void moveMusicHere(other)
              }}
              className={move}
            >
              <MoveIcon />
            </button>
          </Tooltip>
        )}
      </div>
      {others.map((p) => {
        const name = nameOf(p)
        return (
          <div key={p.player} className="flex items-center gap-1">
            <button
              type="button"
              role="menuitemradio"
              aria-checked={other?.player === p.player}
              onClick={() => {
                control(p.player)
                onClose()
              }}
              className={row(other?.player === p.player)}
            >
              <PlayerIcon kind={p.kind} className="size-5 shrink-0" />
              <span className="min-w-0">
                <span className="block truncate text-sm font-semibold">{name}</span>
                <span className="block truncate text-xs text-muted">{onNow(p)}</span>
              </span>
            </button>
            {hasMusic && (
              <Tooltip content={`Move the music to ${name}`}>
                <button
                  type="button"
                  aria-label={`Move the music to ${name}`}
                  onClick={() => {
                    onClose()
                    void moveMusicTo(p)
                  }}
                  className={move}
                >
                  <MoveIcon />
                </button>
              </Tooltip>
            )}
          </div>
        )
      })}
      {!others.length && (
        <p className="px-2 py-2 text-sm text-muted">
          No other players are open. Open Humpback in another browser, the desktop app, or the iPhone app to play there.
        </p>
      )}
    </div>,
    document.body,
  )
}
