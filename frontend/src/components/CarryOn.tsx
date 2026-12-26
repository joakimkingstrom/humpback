import { imageUrl, useActiveLibrary } from '../api/library'
import { elsewhereName, useElsewhere } from '../player/carryOn'
import { useOtherPlayers } from '../player/commands'
import { control, useControlled } from '../player/playingOn'
import { iconButton } from './looks'
import { PlayerIcon } from './PlayingOn'
import { Tooltip } from './Tooltip'

/**
 * While nothing plays here: what another of your players (the iPhone app, another browser, the
 * desktop app) is on, or was last, to carry on with here from where it is. Over the play bar's
 * middle (or the page's foot, with nothing in the bar), until it's taken up or turned down.
 */
export function CarryOnOffer() {
  const { active } = useActiveLibrary()
  const libraryId = active?.id ?? null
  const { there, carryOnHere, notNow } = useElsewhere(libraryId)
  const others = useOtherPlayers()
  // (Not while it's controlled from here: the bar is its remote.)
  const controlling = useControlled() !== null
  if (!there || libraryId === null || controlling) return null
  // (Open now: it can be controlled from here instead.)
  const open = others.find((p) => p.player === there.player && p.there)
  const name = elsewhereName(there)
  const cover = imageUrl(libraryId, there.thumb, 96)
  return (
    <div
      role="region"
      aria-label={`${there.title}${there.artist ? `, ${there.artist}` : ''}: carry on from ${name}`}
      className="fixed left-1/2 z-40 flex max-w-[min(28rem,calc(100vw-2rem))] -translate-x-1/2 items-center gap-3 rounded-2xl border border-border bg-surface-2 p-2 shadow-lg max-md:hidden"
      style={{ bottom: 'calc(var(--np-bottom, 0px) + 0.75rem)' }}
    >
      {/* (Play first, at the left, far from Not now's cross at the right.) */}
      <Tooltip content="Carry on here">
        <button
          type="button"
          aria-label="Carry on here"
          onClick={() => void carryOnHere()}
          className="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent hover:bg-accent-strong"
        >
          <svg viewBox="0 0 24 24" className="ml-0.5 size-4" aria-hidden>
            <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
          </svg>
        </button>
      </Tooltip>
      {cover ? (
        <img src={cover} alt="" className="size-10 shrink-0 rounded-md object-cover" />
      ) : (
        <div aria-hidden className="size-10 shrink-0 rounded-md bg-surface" />
      )}
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{there.title}</p>
        <p className="truncate text-xs text-muted">Carry on from {name}</p>
      </div>
      {open && (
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
      )}
      <Tooltip content="Not now">
        <button type="button" aria-label="Not now" onClick={notNow} className={`${iconButton} shrink-0`}>
          <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" aria-hidden>
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </Tooltip>
    </div>
  )
}
