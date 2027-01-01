import { focusAnchor, usePopoverFocus } from '../focus'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { usePlayerSettings, useSetPreferences } from '../api/hooks'
import { fetchMoarSeen, forgetMoar } from '../api/player'
import { moar, usePlayer } from '../player/engine'
import { Tooltip } from './Tooltip'
import { Help } from './ui'

/**
 * MOAR! (as in the Play mockup): one tap adds another song like this one, right after it (and
 * after any MOAR! added before). The caret beside it opens what MOAR! adds: more by this
 * artist (from the deep cuts to the favourites), or something that sounds like this.
 */
export function MoarButton({ big = false, className = '' }: { big?: boolean; className?: string }) {
  const player = usePlayer()
  const { moar_mode } = usePlayerSettings()
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState(false)
  const caret = useRef<HTMLButtonElement>(null)
  if (player.libraryId === null) return null
  const tip = moar_mode === 'artist' ? 'Another track by this artist, next' : 'A track that sounds like this one, next'
  return (
    <span
      className={`pop-btn inline-flex shrink-0 items-stretch rounded-full bg-accent text-on-accent ${busy ? 'opacity-70' : ''} ${className}`}
    >
      <Tooltip content={tip}>
        <button
          type="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true)
            await moar()
            setBusy(false)
          }}
          className={`rounded-l-full font-display font-bold tracking-wide hover:bg-white/15 active:scale-[.96] ${big ? 'py-1.5 pl-3.5 pr-2 text-sm' : 'py-1 pl-3 pr-1.5 text-xs'}`}
        >
          MOAR!
        </button>
      </Tooltip>
      <Tooltip content="Change what MOAR! adds">
        <button
          ref={caret}
          type="button"
          aria-label="Change what MOAR! adds"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className={`flex items-center rounded-r-full border-l border-on-accent/20 hover:bg-white/15 ${big ? 'pl-1.5 pr-2.5' : 'pl-1 pr-2'}`}
        >
          <svg
            viewBox="0 0 24 24"
            className="size-3.5"
            fill="none"
            stroke="currentColor"
            strokeWidth={2.4}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="m6 9 6 6 6-6" />
          </svg>
        </button>
      </Tooltip>
      {open && <MoarSettings libraryId={player.libraryId} anchor={caret} onClose={() => setOpen(false)} />}
    </span>
  )
}

function MoarSettings({
  libraryId,
  anchor,
  onClose,
}: {
  libraryId: number
  anchor: React.RefObject<HTMLButtonElement | null>
  onClose: () => void
}) {
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  const qc = useQueryClient()
  const box = useRef<HTMLDivElement>(null)
  const [pick, setPick] = useState(settings.moar_pick)
  const seen = useQuery({ queryKey: ['player', libraryId, 'moar-seen'], queryFn: () => fetchMoarSeen(libraryId) })
  const put = (patch: Partial<typeof settings>) => save.mutate({ player: { ...settings, ...patch } })

  // The slider is saved once it stops moving.
  useEffect(() => {
    if (pick === settings.moar_pick) return
    const t = setTimeout(() => put({ moar_pick: pick }), 400)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pick])

  // By the caret: above it in the bar (near the bottom), below it higher up; on screen.
  useLayoutEffect(() => {
    const el = box.current
    const at = anchor.current?.getBoundingClientRect()
    if (!el || !at) return
    const { width, height } = el.getBoundingClientRect()
    el.style.left = `${Math.max(8, Math.min(at.right - width, window.innerWidth - width - 8))}px`
    el.style.top = `${at.top > window.innerHeight / 2 ? at.top - height - 10 : at.bottom + 10}px`
    el.style.visibility = 'visible'
  }, [anchor])
  usePopoverFocus(box, () => anchor.current)
  useEffect(() => {
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && !anchor.current?.contains(e.target as Node) && onClose()
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      focusAnchor(box.current, anchor.current)
      onClose()
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key, true)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', key, true)
    }
  }, [anchor, onClose])

  const option = (mode: 'artist' | 'alike', name: string, help: string, children?: React.ReactNode) => (
    <label
      className={`mb-2 flex cursor-pointer gap-2.5 rounded-xl border p-2.5 text-sm ${settings.moar_mode === mode ? 'border-accent bg-accent/10' : 'border-border hover:border-muted'}`}
    >
      <input
        type="radio"
        name="moar-mode"
        checked={settings.moar_mode === mode}
        onChange={() => put({ moar_mode: mode })}
        className="mt-0.5"
      />
      <span className="min-w-0 flex-1">
        <b className="mb-1 block font-semibold">
          <Help text={help}>{name}</Help>
        </b>
        {children}
      </span>
    </label>
  )
  const count = seen.data ?? 0
  return createPortal(
    <div
      ref={box}
      tabIndex={-1}
      role="dialog"
      aria-label="What MOAR! adds"
      style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
      className="z-50 w-[340px] rounded-xl border border-border glass bg-surface p-3.5 text-text shadow-2xl"
    >
      <h4 className="mb-2.5 text-[13px] font-semibold text-muted">MOAR! adds</h4>
      {option(
        'artist',
        'More by this artist',
        'Track popularity (Last.fm) and your ratings, combined.',
        <>
          <span className="flex items-center gap-2 text-xs text-muted">
            <span>Deep cuts</span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={pick}
              aria-label="Deep cuts to favourites"
              onChange={(e) => setPick(Number(e.target.value))}
              className="min-w-0 flex-1"
              style={{ '--fill': `${pick * 100}%` } as React.CSSProperties}
            />
            <span>Favourites</span>
          </span>
        </>,
      )}
      {option(
        'alike',
        'Something that sounds like this',
        'From the sound analysis: one of the closest tracks, chosen at random (not always the closest, so the same few aren’t added every time). Can be by the same artist.',
      )}
      <div className="mt-1 flex items-center justify-between gap-3 text-xs text-muted">
        <span>Tracks already added ({count} so far) are left out for 30 days.</span>
        {count > 0 && (
          <button
            type="button"
            onClick={async () => {
              await forgetMoar(libraryId)
              void qc.invalidateQueries({ queryKey: ['player', libraryId, 'moar-seen'] })
            }}
            className="shrink-0 font-medium text-accent hover:underline"
          >
            Forget
          </button>
        )}
      </div>
    </div>,
    document.body,
  )
}
