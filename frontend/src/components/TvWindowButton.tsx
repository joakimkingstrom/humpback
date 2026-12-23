import { useEffect, useRef, useState } from 'react'
import { isMac, openTvWindow, TV_WINDOW_ICON, useTvWindowOpen } from '../player/tv'
import { Tooltip } from './Tooltip'
import { Button } from './ui'
import { roundButton } from './looks'

const SEEN = 'humpback-tv-window-help'

/**
 * Now playing's TV-window button: what's playing in its own window, for a TV or a second
 * screen. On a Mac, the first time, it first says how to put that window on a TV with AirPlay
 * (as a separate display, not mirrored); after that a small "?" at its corner says it again.
 * The games have it too (`game`): a game shows there, and the game's window is the remote.
 */
export function TvWindowButton({ game = false }: { game?: boolean }) {
  const open = useTvWindowOpen()
  const mac = isMac()
  const [help, setHelp] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const label = open
    ? game
      ? 'The game is on the TV window, and this is the remote (bring it forward)'
      : 'The TV window is open (bring it forward)'
    : game
      ? 'Show the game in its own window, for a TV, and play it from here'
      : 'Show what’s playing in its own window, for a TV or a second screen'
  useEffect(() => {
    if (!help) return
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setHelp(false)
    const key = (e: KeyboardEvent) => e.key === 'Escape' && (e.stopPropagation(), setHelp(false))
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key, true)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', key, true)
    }
  }, [help])
  const click = () => {
    if (mac && !localStorage.getItem(SEEN)) {
      localStorage.setItem(SEEN, '1')
      setHelp(true)
    } else openTvWindow()
  }
  return (
    <div ref={box} className="group/tv relative">
      <Tooltip content={label}>
        <button
          type="button"
          aria-label="Show it in a TV window"
          aria-pressed={open}
          onClick={click}
          className={`${roundButton} ${open ? 'bg-accent/25 text-accent' : 'bg-surface/50 text-muted'}`}
        >
          <svg
            viewBox="0 0 24 24"
            className="size-[18px]"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d={TV_WINDOW_ICON} />
          </svg>
        </button>
      </Tooltip>
      {mac && (
        <Tooltip content="How to show it on a TV with AirPlay" className="absolute -bottom-1 -right-1">
          <button
            type="button"
            aria-label="How to show it on a TV with AirPlay"
            onClick={() => setHelp((h) => !h)}
            className="flex size-4 items-center justify-center rounded-full border border-border bg-surface-2 text-[10px] font-bold leading-none text-muted opacity-0 transition-opacity hover:text-text focus-visible:opacity-100 group-hover/tv:opacity-100"
          >
            ?
          </button>
        </Tooltip>
      )}
      {help && <AirPlayHelp game={game} onOpen={() => (setHelp(false), openTvWindow())} />}
    </div>
  )
}

/** How to show the TV window on a TV with AirPlay, from a Mac: as a separate display. */
function AirPlayHelp({ game, onOpen }: { game: boolean; onOpen: () => void }) {
  return (
    <div
      role="dialog"
      aria-label="Showing it on a TV"
      className="absolute right-0 top-full z-30 mt-2 w-[min(34rem,calc(100vw-2rem))] rounded-2xl border border-border glass bg-surface p-4 text-sm shadow-xl"
    >
      <p className="font-semibold">Showing it on a TV</p>
      <p className="mt-1.5 text-muted">
        To show it on a TV with AirPlay, choose <b className="text-text">Use as separate display</b>, not Mirror. You keep using your Mac
        while the TV shows only {game ? 'the game' : 'what’s playing'}. Then drag the window to the TV and double-click it for full screen.
      </p>
      <ol className="mt-3 grid grid-cols-3 gap-3 text-xs text-muted">
        <li>
          <ControlCentre />
          <span className="mt-1.5 block">1. Control Centre → Screen Mirroring → your TV</span>
        </li>
        <li>
          <SeparateDisplay />
          <span className="mt-1.5 block">2. Use as separate display</span>
        </li>
        <li>
          <OnTheTv />
          <span className="mt-1.5 block">3. Drag the window to the TV, then double-click it</span>
        </li>
      </ol>
      <div className="mt-4 flex justify-end">
        <Button variant="primary" size="sm" onClick={onOpen}>
          Open the TV window
        </Button>
      </div>
    </div>
  )
}

// --- the drawings (in the app's colours, light or dark) ----------------------------------------

const FRAME = 'aspect-[4/3] w-full rounded-lg border border-border bg-surface-2'

function ControlCentre() {
  return (
    <svg viewBox="0 0 120 90" className={FRAME} aria-hidden>
      {/* The menu bar, Control Centre's switches at its right. */}
      <rect x="0" y="0" width="120" height="10" className="fill-border" />
      <rect x="100" y="2.5" width="9" height="5" rx="1.5" className="fill-accent" />
      {/* Its panel, Screen Mirroring among the tiles. */}
      <rect x="52" y="14" width="62" height="70" rx="6" className="fill-surface stroke-border" />
      <rect x="57" y="19" width="25" height="18" rx="4" className="fill-border" />
      <rect x="85" y="19" width="24" height="18" rx="4" className="fill-border" />
      <rect x="57" y="40" width="52" height="16" rx="4" className="fill-accent/30 stroke-accent" />
      <rect x="61" y="44" width="9" height="7" rx="1" fill="none" className="stroke-accent" strokeWidth="1.2" />
      <text x="72" y="50.3" fontSize="4.6" className="fill-text">
        Screen Mirroring
      </text>
      {/* The TV, chosen. */}
      <rect x="57" y="60" width="52" height="11" rx="3" className="fill-border" />
      <text x="61" y="67.5" fontSize="5.5" className="fill-text">
        Living room TV ✓
      </text>
    </svg>
  )
}

function SeparateDisplay() {
  return (
    <svg viewBox="0 0 120 90" className={FRAME} aria-hidden>
      <rect x="10" y="12" width="100" height="66" rx="6" className="fill-surface stroke-border" />
      <text x="17" y="25" fontSize="6" className="fill-muted">
        Living room TV
      </text>
      <rect x="15" y="31" width="90" height="16" rx="4" className="fill-border/60" />
      <text x="21" y="41.5" fontSize="6" className="fill-muted">
        Mirror built-in display
      </text>
      <rect x="15" y="51" width="90" height="16" rx="4" className="fill-accent/30 stroke-accent" />
      <text x="21" y="61.5" fontSize="6" className="fill-text">
        ✓ Use as separate display
      </text>
    </svg>
  )
}

function OnTheTv() {
  return (
    <svg viewBox="0 0 120 90" className={FRAME} aria-hidden>
      {/* The Mac. */}
      <rect x="6" y="40" width="44" height="28" rx="2" className="fill-surface stroke-border" />
      <path d="M2 70h52" className="stroke-border" strokeWidth="3" strokeLinecap="round" />
      {/* The TV, the window full screen on it. */}
      <rect x="58" y="12" width="56" height="38" rx="2" className="fill-surface stroke-border" />
      <path d="M78 56h16" className="stroke-border" strokeWidth="2" strokeLinecap="round" />
      <rect x="61" y="15" width="50" height="32" rx="1" className="fill-accent/30" />
      <rect x="64" y="19" width="14" height="14" rx="1" className="fill-accent" />
      <rect x="81" y="22" width="24" height="3" rx="1" className="fill-text/60" />
      <rect x="81" y="28" width="16" height="2.5" rx="1" className="fill-text/40" />
      {/* Dragged across. */}
      <path d="M38 46c10-10 16-12 20-14" fill="none" className="stroke-accent" strokeWidth="1.5" strokeDasharray="3 2" />
      <path d="M53 29l5 3-4 4" fill="none" className="stroke-accent" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
