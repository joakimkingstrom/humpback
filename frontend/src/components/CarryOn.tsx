import { offerLabel, type Offer } from '../player/carryOn'
import { control } from '../player/playingOn'
import { iconButton } from './looks'
import { PlayerIcon } from './PlayingOn'
import { Tooltip } from './Tooltip'

/*
 * While nothing plays here: what another of your players (the iPhone app, another browser, the
 * desktop app) is on, or was last, to carry on with here from where it is. It's in the play bar:
 * with nothing in the bar, it's what the bar shows (NowPlayingBar's IdleBar); with something
 * paused, it's beside that track (CarryOnChip), until it's taken up or turned down.
 */

function PlayGlyph({ className }: { className: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
    </svg>
  )
}

/** Carry on here: in the middle of the empty bar, as its Play is with a track. */
export function CarryOnPlay({ offer }: { offer: Offer }) {
  return (
    <Tooltip content="Carry on here">
      <button
        type="button"
        aria-label="Carry on here"
        onClick={() => void offer.carryOnHere()}
        className="pop-btn mx-1 flex size-11 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent transition-transform hover:bg-accent-strong hover:scale-105"
      >
        <PlayGlyph className="ml-0.5 size-5" />
      </button>
    </Tooltip>
  )
}

/** Control that player from here instead, while it's open. */
export function CarryOnControl({ offer: { open, name } }: { offer: Offer }) {
  if (!open) return null
  return (
    <Tooltip content={`Control ${name} from here`}>
      <button
        type="button"
        aria-label={`Control ${name} from here`}
        onClick={() => control(open.player)}
        className={`${iconButton} shrink-0`}
      >
        <PlayerIcon kind={open.kind} className="size-4" />
      </button>
    </Tooltip>
  )
}

export function CarryOnNotNow({ offer }: { offer: Offer }) {
  return (
    <Tooltip content="Not now">
      <button type="button" aria-label="Not now" onClick={offer.notNow} className={`${iconButton} shrink-0`}>
        <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" aria-hidden>
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </Tooltip>
  )
}

/** The offer beside a paused track: its cover carries on here. `small`: without its words (the
 * cover's tooltip has them), where there's no room for them. */
export function CarryOnChip({ offer, small = false }: { offer: Offer; small?: boolean }) {
  const { there, name, cover } = offer
  return (
    <div
      role="region"
      aria-label={offerLabel(offer)}
      className="flex shrink-0 items-center gap-2 rounded-xl border border-border bg-surface-2/60 p-1.5"
    >
      <Tooltip content={small ? `Carry on here: ${there.title}, from ${name}` : 'Carry on here'}>
        <button
          type="button"
          aria-label="Carry on here"
          onClick={() => void offer.carryOnHere()}
          className="group/carry relative flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-md bg-surface"
        >
          {cover && <img src={cover} alt="" className="absolute inset-0 size-full object-cover" />}
          <span className="relative flex size-6 items-center justify-center rounded-full bg-accent text-on-accent shadow group-hover/carry:bg-accent-strong">
            <PlayGlyph className="ml-px size-3" />
          </span>
        </button>
      </Tooltip>
      {!small && (
        <div className="max-w-48 min-w-0">
          <p className="truncate text-xs font-medium">{there.title}</p>
          <p className="truncate text-xs text-muted">Carry on from {name}</p>
        </div>
      )}
      {!small && <CarryOnControl offer={offer} />}
      <CarryOnNotNow offer={offer} />
    </div>
  )
}
