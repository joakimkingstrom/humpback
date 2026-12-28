import { offerLabel, type Offer } from '../player/carryOn'
import { iconButton } from './looks'
import { Tooltip } from './Tooltip'

/**
 * What another of your players (the iPhone app, another browser, the desktop app) is on, or was
 * last, to carry on with here from where it is, until it's taken up or turned down. It belongs
 * to the "Playing on" button (PlayingOn.tsx): with nothing in the play bar it's beside the
 * button's icon, and with something paused it's the first thing in the button's list.
 */
export function CarryOn({ offer, wide = false, onDone }: { offer: Offer; wide?: boolean; onDone?: () => void }) {
  const { there, name, cover } = offer
  return (
    <div role="region" aria-label={offerLabel(offer)} className="flex min-w-0 flex-1 items-center gap-2">
      <Tooltip content="Carry on here">
        <button
          type="button"
          aria-label="Carry on here"
          onClick={() => {
            onDone?.()
            void offer.carryOnHere()
          }}
          className="group/carry relative flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-md bg-surface"
        >
          {cover && <img src={cover} alt="" className="absolute inset-0 size-full object-cover" />}
          <span className="relative flex size-6 items-center justify-center rounded-full bg-accent text-on-accent shadow group-hover/carry:bg-accent-strong">
            <svg viewBox="0 0 24 24" className="ml-px size-3" aria-hidden>
              <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
            </svg>
          </span>
        </button>
      </Tooltip>
      <div className={`min-w-0 ${wide ? 'flex-1' : 'max-w-56'}`}>
        <p className={`truncate font-medium ${wide ? 'text-sm' : 'text-xs'}`}>{there.title}</p>
        <p className="truncate text-xs text-muted">Carry on from {name}</p>
      </div>
      <Tooltip content="Not now">
        <button
          type="button"
          aria-label="Not now"
          onClick={() => {
            onDone?.()
            offer.notNow()
          }}
          className={`${iconButton} shrink-0`}
        >
          <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" aria-hidden>
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </Tooltip>
    </div>
  )
}
