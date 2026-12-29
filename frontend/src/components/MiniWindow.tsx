import { useEffect, useRef } from 'react'
import { useOtherPlayers } from '../player/commands'
import { usePlayer } from '../player/engine'
import { closeMini, news, openMini, tellMini, useMiniOpen, type MiniState } from '../player/mini'
import { useOnSaved } from '../player/miniHooks'
import { controlling, useShownPlayer } from '../player/playingOn'
import { Tooltip } from './Tooltip'

const saidSaved = () => tellMini({ type: 'saved' })

/** While the mini window's open, it's told what plays here, as it changes. Nothing to draw. */
export function MiniWindowFeed() {
  const open = useMiniOpen()
  return open ? <Feed key={open} /> : null
}

function Feed() {
  const own = usePlayer()
  const shown = useShownPlayer()
  const others = useOtherPlayers()
  const last = useRef<MiniState | null>(null)
  useEffect(() => {
    const next: MiniState = { own, shown: shown === own ? null : shown, controlled: controlling(), others }
    tellMini(news(last.current, next))
    last.current = next
  }, [own, shown, others])
  useOnSaved(saidSaved)
  return null
}

/** The bar's button: open the mini window, or close it. */
export function MiniWindowButton() {
  const open = useMiniOpen() > 0
  const label = open ? 'Close the mini window' : 'Mini window'
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={open}
        onClick={() => (open ? closeMini() : void openMini())}
        className={`flex size-9 items-center justify-center rounded-full transition-colors hover:bg-surface-2 ${open ? 'text-accent' : 'text-muted hover:text-text'}`}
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
          <path d="M21 10V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h4" />
          <rect x="12" y="13" width="10" height="8" rx="1.5" />
        </svg>
      </button>
    </Tooltip>
  )
}
