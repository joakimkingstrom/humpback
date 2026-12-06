import { useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { go, useAppHistory, useSwipe } from '../appNavigation'
import { nativeBridge } from '../player/native'
import { reloadPlay, useReloading } from '../reload'
import { iconButton } from './looks'
import { Tooltip } from './Tooltip'

/** The desktop app's back, forward and reload, at the header's left as in a browser (a browser
 * has its own, so they're only in the app). */
export function AppNavButtons() {
  const native = nativeBridge()
  const history = useAppHistory()
  const reloading = useReloading()
  const qc = useQueryClient()
  if (!native) return null
  const mac = native.platform === 'darwin'
  const key = (k: string) => (mac ? `⌘${k}` : `Ctrl+${k}`)
  return (
    <div className="-ml-1 flex shrink-0 items-center gap-0.5">
      <NavButton label="Back" keys={key('[')} disabled={!history.back} onClick={() => go('back')}>
        <path d="m15 18-6-6 6-6" />
      </NavButton>
      <NavButton label="Forward" keys={key(']')} disabled={!history.forward} onClick={() => go('forward')}>
        <path d="m9 18 6-6-6-6" />
      </NavButton>
      <NavButton
        label="Reload"
        keys={key('R')}
        note="the music keeps playing"
        disabled={reloading}
        onClick={() => void reloadPlay(qc)}
        spin={reloading}
      >
        <path d="M20 11a8 8 0 1 0-2.3 5.7" />
        <path d="M20 4v7h-7" />
      </NavButton>
    </div>
  )
}

function NavButton({
  label,
  keys,
  note,
  disabled,
  onClick,
  spin = false,
  children,
}: {
  label: string
  keys: string
  note?: string
  disabled: boolean
  onClick: () => void
  spin?: boolean
  children: ReactNode
}) {
  return (
    <Tooltip
      content={
        <>
          {label} <span className="text-muted">{keys}</span>
          {note && <span className="block text-muted">({note})</span>}
        </>
      }
    >
      <button type="button" aria-label={label} aria-keyshortcuts={keys} disabled={disabled} onClick={onClick} className={iconButton}>
        <svg
          viewBox="0 0 24 24"
          className={`size-5 ${spin ? 'animate-spin' : ''}`}
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          {children}
        </svg>
      </button>
    </Tooltip>
  )
}

/** A trackpad swipe under way: an arrow comes in from the window's edge, the way it goes, and
 * fills once letting go would go there. */
export function SwipeArrow() {
  const swipe = useSwipe()
  if (!swipe) return null
  const back = swipe.to === 'back'
  const there = swipe.progress >= 1
  // (From just outside the edge to a little way in.)
  const shift = (1 - swipe.progress) * 64
  return (
    <div
      aria-hidden
      className={`pointer-events-none fixed top-1/2 z-50 -translate-y-1/2 ${back ? 'left-3' : 'right-3'}`}
      style={{ transform: `translate(${back ? -shift : shift}px, -50%)`, opacity: Math.min(1, swipe.progress * 1.5) }}
    >
      <div
        className={`pop-outline flex size-11 items-center justify-center rounded-full shadow-lg transition-colors ${
          there ? 'bg-accent text-on-accent' : 'bg-surface-2 text-text'
        }`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-5"
          fill="none"
          stroke="currentColor"
          strokeWidth={2.4}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          {back ? <path d="M19 12H5m6-6-6 6 6 6" /> : <path d="M5 12h14m-6-6 6 6-6 6" />}
        </svg>
      </div>
    </div>
  )
}
