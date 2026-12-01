import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { imageUrl } from '../api/library'
import type { QueueItem } from '../api/player'
import { formatDuration } from '../format'
import {
  current,
  cycleRepeat,
  dismissError,
  jumpTo,
  next,
  previous,
  restore,
  seek,
  setVolume,
  stop,
  toggle,
  toggleMute,
  toggleShuffle,
  usePlayer,
  type PlayerState,
} from '../player/engine'
import { formatLabel } from '../player/format'
import { Tooltip } from './Tooltip'

/**
 * The now-playing bar, at the foot of every page while something is playing or paused (as
 * in the Play mockup): the cover, the song and its format; shuffle, previous, play, next,
 * repeat and stop; the song's progress along the bar's top edge (it grows under the pointer
 * and shows the times; press or drag anywhere on it); the queue; the volume. Desktop only:
 * on a phone the app stays as it is.
 */
export function NowPlayingBar() {
  const player = usePlayer()
  useEffect(() => void restore(), [])
  const item = current()
  if (!item || player.serverId === null) return null
  return (
    <>
      <div className="h-[76px] shrink-0 max-md:hidden" aria-hidden />
      <section
        aria-label="Now playing"
        className="np-in fixed max-md:hidden inset-x-0 bottom-0 z-30 border-t border-border bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur"
      >
        <Progress player={player} />
        {player.error && <ErrorLine text={player.error} />}
        <div className="mx-auto flex h-[76px] max-w-6xl items-center gap-4 px-4">
          <SongInfo serverId={player.serverId} item={item} />
          <Controls player={player} />
          <div className="flex flex-1 items-center justify-end gap-1">
            <QueueButton player={player} />
            <Volume player={player} />
          </div>
        </div>
      </section>
    </>
  )
}

// --- the song -----------------------------------------------------------------------------

function SongInfo({ serverId, item }: { serverId: number; item: QueueItem }) {
  const src = imageUrl(serverId, item.thumb, 160)
  return (
    <div className="flex min-w-0 flex-1 items-center gap-3">
      {src ? (
        <img src={src} alt="" className="size-12 shrink-0 rounded-md object-cover shadow" />
      ) : (
        <div className="size-12 shrink-0 rounded-md bg-surface-2" aria-hidden />
      )}
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="truncate text-sm font-semibold">{item.title}</span>
          <FormatBadge item={item} />
        </div>
        <div className="truncate text-xs text-muted">{[item.artist, item.album].filter(Boolean).join(' · ')}</div>
      </div>
    </div>
  )
}

function FormatBadge({ item }: { item: QueueItem }) {
  const label = formatLabel(item)
  if (!label) return null
  return (
    <Tooltip content="The file, as Plex has it: played as it is" className="shrink-0">
      <span className="rounded border border-border px-1.5 py-px text-[10px] font-semibold tracking-wide text-muted tabular-nums">
        {label}
      </span>
    </Tooltip>
  )
}

// --- the controls -------------------------------------------------------------------------

function IconButton({
  label,
  tip,
  onClick,
  pressed,
  className = '',
  children,
}: {
  label: string
  tip?: string
  onClick: () => void
  pressed?: boolean
  className?: string
  children: ReactNode
}) {
  return (
    <Tooltip content={tip ?? label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={pressed}
        onClick={onClick}
        className={`relative flex size-9 items-center justify-center rounded-full transition-colors hover:bg-surface-2 ${
          pressed ? 'text-accent' : 'text-muted hover:text-text'
        } ${className}`}
      >
        {children}
      </button>
    </Tooltip>
  )
}

function Controls({ player }: { player: PlayerState }) {
  const busy = player.status === 'playing' || player.status === 'loading'
  const repeatTip =
    player.repeat === 'off' ? 'Repeat' : player.repeat === 'all' ? 'Repeating all (click: just this song)' : 'Repeating this song (click: stop)'
  return (
    <div className="flex shrink-0 items-center gap-1">
      <IconButton label="Shuffle" tip={player.shuffled ? 'Shuffle: on' : 'Shuffle'} pressed={player.shuffled} onClick={() => void toggleShuffle()}>
        <Icon d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
      </IconButton>
      <IconButton label="Previous" tip="Previous (or back to the start)" onClick={previous}>
        <Icon d="M19 20 9 12l10-8v16ZM5 19V5" />
      </IconButton>
      <Tooltip content={busy ? 'Pause' : 'Play'}>
        <button
          type="button"
          aria-label={busy ? 'Pause' : 'Play'}
          onClick={toggle}
          className="mx-1 flex size-11 items-center justify-center rounded-full bg-text text-bg transition-transform hover:scale-105"
        >
          {busy ? (
            <svg viewBox="0 0 24 24" className="size-5" aria-hidden>
              <rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
              <rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" className="ml-0.5 size-5" aria-hidden>
              <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
            </svg>
          )}
        </button>
      </Tooltip>
      <IconButton label="Next" onClick={next}>
        <Icon d="m5 4 10 8-10 8V4ZM19 5v14" />
      </IconButton>
      <IconButton label="Repeat" tip={repeatTip} pressed={player.repeat !== 'off'} onClick={cycleRepeat}>
        <Icon d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3" />
        {player.repeat === 'one' && <span className="absolute text-[8px] font-bold">1</span>}
      </IconButton>
      <IconButton label="Stop and close the player" onClick={stop}>
        <svg viewBox="0 0 24 24" className="size-4" aria-hidden>
          <rect x="5" y="5" width="14" height="14" rx="1.5" fill="currentColor" />
        </svg>
      </IconButton>
    </div>
  )
}

function Icon({ d, className = 'size-[18px]' }: { d: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  )
}

// --- the progress line --------------------------------------------------------------------

/** Along the bar's top edge: grows under the pointer and shows the times; press anywhere on
 * it, or drag, to move through the song. */
function Progress({ player }: { player: PlayerState }) {
  const line = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<number | null>(null)
  const [drag, setDrag] = useState<number | null>(null)
  const length = player.duration
  const shown = drag ?? player.position
  const fraction = length ? Math.min(1, shown / length) : 0
  const at = (e: { clientX: number }) => {
    const r = line.current!.getBoundingClientRect()
    return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * length
  }
  const down = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!length || e.button !== 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    setDrag(at(e))
  }
  return (
    <div
      ref={line}
      role="slider"
      tabIndex={0}
      aria-label="Where in the song"
      aria-valuemin={0}
      aria-valuemax={Math.round(length)}
      aria-valuenow={Math.round(shown)}
      aria-valuetext={`${clock(shown)} of ${clock(length)}`}
      className="group absolute inset-x-0 -top-2 h-4 cursor-pointer touch-none"
      onPointerDown={down}
      onPointerMove={(e) => {
        setHover(at(e))
        if (drag !== null) setDrag(at(e))
      }}
      onPointerUp={(e) => {
        if (drag === null) return
        seek(at(e))
        setDrag(null)
      }}
      onPointerCancel={() => setDrag(null)}
      onPointerLeave={() => setHover(null)}
      onKeyDown={(e) => {
        if (e.key === 'ArrowRight') seek(player.position + 5)
        if (e.key === 'ArrowLeft') seek(player.position - 5)
      }}
    >
      <div className="absolute inset-x-0 top-2 h-[3px] bg-border transition-[height,top] group-hover:top-[5px] group-hover:h-[6px]">
        <div className="h-full bg-accent" style={{ width: `${fraction * 100}%` }} />
        <div
          className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent opacity-0 shadow transition-opacity group-hover:opacity-100"
          style={{ left: `${fraction * 100}%` }}
          aria-hidden
        />
      </div>
      {(hover !== null || drag !== null) && length > 0 && (
        <div className="pointer-events-none absolute -top-5 flex w-full justify-between px-3 text-[11px] text-muted tabular-nums">
          <span>{clock(shown)}</span>
          <span>{clock(length)}</span>
        </div>
      )}
    </div>
  )
}

/** m:ss (0:00 at the start, which formatDuration leaves out). */
function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

function ErrorLine({ text }: { text: string }) {
  return (
    <div role="status" className="mx-auto flex max-w-6xl items-center gap-2 px-4 pt-2 text-xs text-warn">
      <span className="truncate">{text}</span>
      <button type="button" onClick={dismissError} className="shrink-0 text-muted underline hover:text-text">
        OK
      </button>
    </div>
  )
}

// --- the queue ----------------------------------------------------------------------------

function QueueButton({ player }: { player: PlayerState }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  const before = player.items.slice(Math.max(0, player.index - 12), player.index)
  const after = player.items.slice(player.index + 1, player.index + 13)
  const left = player.total - player.index - 1 - after.length
  return (
    <div ref={box} className="relative">
      <IconButton label="Queue" tip="What's playing next" pressed={open} onClick={() => setOpen((o) => !o)}>
        <Icon d="M3 6h13M3 12h13M3 18h9M19 14v7M16 18l3 3 3-3" />
      </IconButton>
      {open && (
        <div className="absolute bottom-12 right-0 z-40 max-h-[60vh] w-80 overflow-y-auto rounded-xl border border-border bg-surface p-2 shadow-2xl">
          {player.label && <div className="px-2 pb-1 pt-1 text-xs font-semibold uppercase tracking-wider text-muted">{player.label}</div>}
          <ol>
            {before.map((x) => (
              <QueueRow key={x.item_id} serverId={player.serverId!} item={x} faded />
            ))}
            <QueueRow serverId={player.serverId!} item={player.items[player.index]} now />
            {after.map((x) => (
              <QueueRow key={x.item_id} serverId={player.serverId!} item={x} />
            ))}
          </ol>
          {left > 0 && <p className="px-2 pt-2 text-xs text-muted">And {left} more</p>}
        </div>
      )}
    </div>
  )
}

function QueueRow({ serverId, item, now = false, faded = false }: { serverId: number; item: QueueItem; now?: boolean; faded?: boolean }) {
  const src = imageUrl(serverId, item.thumb, 80)
  return (
    <li>
      <button
        type="button"
        onClick={() => !now && jumpTo(item.item_id)}
        aria-current={now ? 'true' : undefined}
        className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left hover:bg-surface-2 ${faded ? 'opacity-55' : ''} ${now ? 'bg-surface-2' : ''}`}
      >
        {src ? <img src={src} alt="" className="size-8 shrink-0 rounded object-cover" /> : <span className="size-8 shrink-0 rounded bg-surface-2" />}
        <span className="min-w-0 flex-1">
          <span className={`block truncate text-sm ${now ? 'font-semibold text-accent' : ''}`}>{item.title}</span>
          <span className="block truncate text-xs text-muted">{item.artist}</span>
        </span>
        <span className="text-xs text-muted tabular-nums">{formatDuration(item.duration_ms)}</span>
      </button>
    </li>
  )
}

// --- the volume ---------------------------------------------------------------------------

function Volume({ player }: { player: PlayerState }) {
  const level = player.muted ? 0 : player.volume
  return (
    <div className="hidden items-center gap-1 sm:flex">
      <IconButton label={player.muted ? 'Unmute' : 'Mute'} onClick={toggleMute}>
        {level === 0 ? <Icon d="M11 5 6 9H2v6h4l5 4V5ZM22 9l-6 6M16 9l6 6" /> : <Icon d="M11 5 6 9H2v6h4l5 4V5ZM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14" />}
      </IconButton>
      <input
        type="range"
        min={0}
        max={1}
        step={0.01}
        value={level}
        aria-label="Volume"
        onChange={(e) => setVolume(Number(e.target.value))}
        className="w-24"
        style={{ '--fill': `${level * 100}%` } as CSSProperties}
      />
    </div>
  )
}
