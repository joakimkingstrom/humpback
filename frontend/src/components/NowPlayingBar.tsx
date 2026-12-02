import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import { imageUrl } from '../api/library'
import { useLevels, type QueueItem } from '../api/player'
import { heights, outline } from '../player/levels'
import { sessionKeys } from '../api/sessions'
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
  showError,
  stop,
  toggle,
  toggleMute,
  toggleShuffle,
  usePlayer,
  type PlayerState,
} from '../player/engine'
import { formatLabel } from '../player/format'
import { openNowPlaying } from '../player/nowPlaying'
import { saveThisSession } from '../player/sessions'
import { signalPath, summary } from '../player/signalPath'
import { BAR_HEIGHT, between, curve, geometry, linePoints, MINI_SIZES, playedPath, trackPath, type Geometry, type MiniSize } from '../player/shape'
import { startCasting, stopCasting, useCast } from '../player/cast'
import { DjButton } from './StationTuner'
import { MoarButton } from './Moar'
import { Tooltip } from './Tooltip'

/**
 * The now-playing bar, at the foot of every page while something is playing or paused (as
 * in the Play mockup): the cover, the song and its format; shuffle, previous, play, next,
 * repeat and stop; the song's progress along the bar's top edge (it grows under the pointer
 * and shows the times; press or drag anywhere on it); the queue; the volume; the mini player.
 *
 * The mini player: the bar shrinks into its cover at the bottom left (S, M or L), only changing
 * shape (see player/shape.ts), the progress line becoming a ring round the cover. Hover it to
 * play or pause, or to go back to the bar. Desktop only: on a phone the app stays as it is.
 */
export function NowPlayingBar() {
  const player = usePlayer()
  useEffect(() => void restore(), [])
  const [mini, setMini] = useMiniPlayer()
  const item = current()
  // What's fixed at the foot of the page (the background's button) moves up above the bar.
  const barShown = Boolean(item) && player.serverId !== null && !mini
  useEffect(() => {
    document.documentElement.style.setProperty('--np-bottom', barShown ? `${BAR_HEIGHT}px` : '0px')
    return () => document.documentElement.style.setProperty('--np-bottom', '0px')
  }, [barShown])
  if (!item || player.serverId === null) {
    // Nothing playing (a radio that couldn't start, say): the message on its own.
    return player.error ? (
      <div className="fixed bottom-4 left-4 z-30 max-md:hidden">
        <ErrorLine text={player.error} mini alone />
      </div>
    ) : null
  }
  return (
    <>
      <div className={`shrink-0 max-md:hidden ${mini ? '' : 'h-[76px]'}`} aria-hidden />
      <Frame player={player} item={item} mini={mini} setMini={setMini} />
    </>
  )
}

const MINI_KEY = 'plekstender-mini-player'

/** Whether the bar is the mini player (remembered in this browser), and its size (Settings →
 * Player). */
function useMiniPlayer(): [MiniSize | null, (on: boolean) => void] {
  const [on, setOn] = useState(() => localStorage.getItem(MINI_KEY) === '1')
  const size = usePlayerSettings().mini_size
  const set = (value: boolean) => {
    localStorage.setItem(MINI_KEY, value ? '1' : '0')
    setOn(value)
  }
  return [on ? (size in MINI_SIZES ? size : 'm') : null, set]
}

const MOVE = curve()

function Frame({ player, item, mini, setMini }: { player: PlayerState; item: QueueItem; mini: MiniSize | null; setMini: (on: boolean) => void }) {
  const frame = useRef<HTMLElement>(null)
  const clip = useRef<HTMLDivElement>(null)
  const cover = useRef<HTMLDivElement>(null)
  const parts = useRef<HTMLDivElement>(null)
  const track = useRef<SVGPathElement>(null)
  const played = useRef<SVGPathElement>(null)
  const shape = useRef<Geometry | null>(null)
  const points = useRef<[number, number][]>([])
  const fraction = useRef(0)
  const [isMini, setIsMini] = useState(Boolean(mini)) // (once the move's done)
  const [hot, setHot] = useState(false) // the progress line under the pointer

  const frac = player.duration ? player.position / player.duration : 0
  // The song's curve along the top edge, as in now playing (the line again in the mini
  // player's ring, and while there's none).
  const levels = useLevels(player.serverId, item.rating_key)
  const curve = useMemo(() => outline(heights(levels.data ?? []), 1000), [levels.data])
  const curved = Boolean(curve) && !isMini && !mini

  const paint = (g: Geometry) => {
    shape.current = g
    const f = frame.current?.style
    if (!f) return
    f.left = `${g.x}px`
    f.bottom = `${g.b}px`
    f.width = `${g.w}px`
    f.height = `${g.h}px`
    clip.current!.style.borderRadius = `${g.r}px`
    clip.current!.style.boxShadow = g.mini ? `0 ${14 * g.mini}px ${40 * g.mini}px rgba(0,0,0,${0.5 * g.mini})` : ''
    const c = cover.current!.style
    c.left = `${g.cx}px`
    c.top = `${g.cy}px`
    c.width = c.height = `${g.cs}px`
    c.borderRadius = `${g.cr}px`
    // The controls move with the bar's right edge: in behind the cover as it narrows.
    const full = window.innerWidth
    const p = parts.current!.style
    p.width = `${full - 78}px`
    p.transform = g.w < full ? `translateX(${(g.w - full).toFixed(1)}px)` : ''
    p.visibility = g.mini > 0.98 ? 'hidden' : ''
    points.current = linePoints(g)
    track.current!.setAttribute('d', trackPath(points.current))
    track.current!.style.opacity = g.mini > 0 && g.mini < 1 ? '0' : '' // (only the played part curls)
    played.current!.setAttribute('d', playedPath(points.current, fraction.current))
  }

  // Where the frame should be: moved there along the curve (or put there at once).
  useLayoutEffect(() => {
    fraction.current = frac
    const to = geometry(mini, window.innerWidth)
    const from = shape.current
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (!from || still) {
      paint(to)
      setIsMini(Boolean(mini))
      return
    }
    setIsMini(false)
    let raf = 0
    const start = performance.now()
    const step = (now: number) => {
      const i = Math.min(MOVE.length - 1, Math.floor(now - start))
      paint(between(from, to, MOVE[i]))
      if (i < MOVE.length - 1) raf = requestAnimationFrame(step)
      else setIsMini(Boolean(mini))
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mini])

  // The played part follows the song; the bar follows the window's width.
  useEffect(() => {
    fraction.current = frac
    if (points.current.length) played.current?.setAttribute('d', playedPath(points.current, frac))
  }, [frac])
  useEffect(() => {
    const resize = () => {
      if (shape.current && !mini) paint(geometry(null, window.innerWidth))
    }
    window.addEventListener('resize', resize)
    return () => window.removeEventListener('resize', resize)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mini])

  const busy = player.status === 'playing' || player.status === 'loading'
  const src = imageUrl(player.serverId!, item.thumb, 320)
  return (
    <section ref={frame} aria-label="Now playing" className="np-in fixed z-30 max-md:hidden" style={{ left: 0, bottom: 0, width: '100%', height: BAR_HEIGHT }}>
      <div ref={clip} className="absolute inset-0 overflow-hidden border-t border-border bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur">
        <div ref={parts} className="absolute left-[78px] top-0 flex h-[76px] items-center gap-4 pr-4">
          <SongText item={item} />
          <Controls player={player} />
          <div className="flex flex-1 items-center justify-end gap-1">
            <DjButton />
            <MoarButton />
            <QueueButton player={player} />
            <BarCast />
            <Volume player={player} />
            <IconButton label="Mini player" tip="Mini player" onClick={() => setMini(true)}>
              <Icon d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7" />
            </IconButton>
          </div>
        </div>
      </div>
      <div ref={cover} data-np-cover className="group/mini absolute overflow-hidden bg-surface-2 shadow" style={{ left: 10, top: 10, width: 56, height: 56 }}>
        {src && <img src={src} alt="" className="size-full object-cover" draggable={false} />}
        {!isMini && !mini && (
          <Tooltip content="Now playing" className="absolute inset-0">
            <button
              type="button"
              aria-label="Open now playing"
              onClick={(e) => openNowPlaying(e.currentTarget)}
              className="flex size-full items-center justify-center bg-black/40 text-white opacity-0 transition-opacity hover:opacity-100 focus-visible:opacity-100"
            >
              <Icon d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" className="size-5" />
            </button>
          </Tooltip>
        )}
        {isMini && (
          <div className="absolute inset-0 flex items-center justify-center bg-black/35 opacity-0 transition-opacity group-hover/mini:opacity-100 focus-within:opacity-100">
            <Tooltip content={busy ? 'Pause' : 'Play'}>
              <button type="button" aria-label={busy ? 'Pause' : 'Play'} onClick={toggle} className="flex size-10 items-center justify-center rounded-full bg-white/90 text-black">
                <PlayPauseGlyph busy={busy} />
              </button>
            </Tooltip>
            <Tooltip content="Back to the bar" className="absolute right-1 top-1">
              <button type="button" aria-label="Back to the bar" onClick={() => setMini(false)} className="flex size-6 items-center justify-center rounded-full bg-black/50 text-white">
                <Icon d="M15 3h6v6M21 3l-7 7" className="size-3.5" />
              </button>
            </Tooltip>
          </div>
        )}
      </div>
      <svg className={`pointer-events-none absolute left-0 top-0 overflow-visible ${hot ? 'np-hot' : ''} ${curved ? 'np-curved' : ''}`} width="1" height="1" aria-hidden>
        <path ref={track} className="np-track" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        <path ref={played} className="np-played" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      {curved && curve && <BarCurve key={item.item_id} curve={curve} done={frac} hot={hot} />}
      {!isMini && !mini && <Progress player={player} onHot={setHot} />}
      {player.error ? <ErrorLine text={player.error} mini={Boolean(mini)} /> : player.note && <NoteLine text={player.note} mini={Boolean(mini)} />}
    </section>
  )
}

function PlayPauseGlyph({ busy }: { busy: boolean }) {
  return busy ? (
    <svg viewBox="0 0 24 24" className="size-5" aria-hidden>
      <rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
      <rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
    </svg>
  ) : (
    <svg viewBox="0 0 24 24" className="ml-0.5 size-5" aria-hidden>
      <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
    </svg>
  )
}

// --- the song -----------------------------------------------------------------------------

function SongText({ item }: { item: QueueItem }) {
  return (
    <div className="min-w-0 flex-1">
      <div className="flex items-center gap-2">
        <span className="truncate text-sm font-semibold">{item.title}</span>
        <FormatBadge item={item} />
      </div>
      <div className="truncate text-xs text-muted">{[item.artist, item.album].filter(Boolean).join(' · ')}</div>
    </div>
  )
}

/** The file's format ("FLAC 16/44.1"): a click shows the signal path. */
/** The file's format; a click shows the signal path (in the bar and in now playing). */
export function FormatBadge({ item, big = false }: { item: QueueItem; big?: boolean }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const open = anchor !== null
  const label = formatLabel(item)
  if (!label) return null
  return (
    <>
      <Tooltip content="Signal path" className="shrink-0">
        <button
          type="button"
          aria-expanded={open}
          aria-haspopup="dialog"
          onClick={(e) => setAnchor(open ? null : e.currentTarget)}
          className={`rounded border px-1.5 py-px font-semibold tracking-wide tabular-nums ${big ? 'text-[11px] leading-[18px]' : 'text-[10px]'} ${
            open ? 'border-accent text-accent' : 'border-border text-muted hover:border-muted hover:text-text'
          }`}
        >
          {label}
        </button>
      </Tooltip>
      {anchor && <SignalPathPanel item={item} anchor={anchor} onClose={() => setAnchor(null)} />}
    </>
  )
}

/** The output's own rate and channels, from the browser's audio (asked once). */
let outputInfo: { sampleRate: number | null; channels: number | null } | null = null
function outputOf(): { sampleRate: number | null; channels: number | null } {
  if (outputInfo) return outputInfo
  outputInfo = { sampleRate: null, channels: null }
  const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctx) return outputInfo
  try {
    const ctx = new Ctx()
    outputInfo = { sampleRate: ctx.sampleRate, channels: ctx.destination.maxChannelCount || null }
    void ctx.close()
  } catch {
    // (no audio here: the path says less)
  }
  return outputInfo
}

function SignalPathPanel({ item, anchor, onClose }: { item: QueueItem; anchor: HTMLElement | null; onClose: () => void }) {
  const player = usePlayer()
  const box = useRef<HTMLDivElement>(null)
  const out = { ...outputOf(), volume: player.volume, muted: player.muted }
  const steps = signalPath(item, out)
  useLayoutEffect(() => {
    const el = box.current
    const r = anchor?.getBoundingClientRect()
    if (!el || !r) return
    const { width, height } = el.getBoundingClientRect()
    el.style.left = `${Math.max(8, Math.min(r.left - 16, window.innerWidth - width - 8))}px`
    el.style.top = `${Math.max(8, r.top - height - 12)}px`
    el.style.visibility = 'visible'
  }, [anchor])
  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node) && !anchor?.contains(e.target as Node)) onClose()
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('pointerdown', away, true)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away, true)
      document.removeEventListener('keydown', key)
    }
  }, [anchor, onClose])
  return createPortal(
    // (In the page, not the bar: the bar's blur would keep it inside the bar.)
    <div
      ref={box}
      role="dialog"
      aria-label="Signal path"
      className="fixed z-50 w-80 rounded-xl border border-border bg-surface p-4 text-sm shadow-2xl"
      style={{ visibility: 'hidden', left: 0, top: 0 }}
    >
      <h2 className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-muted">Signal path</h2>
      <ol className="relative space-y-3">
        <span className="absolute bottom-2 left-[5px] top-2 w-px bg-border" aria-hidden />
        {steps.map((step) => (
          <li key={step.name} className="relative flex gap-3">
            <span
              className={`relative mt-1 size-[11px] shrink-0 rounded-full border-2 border-surface ${step.changed ? 'bg-warn' : 'bg-ok'}`}
              aria-hidden
            />
            <div className="min-w-0">
              <div className="text-xs text-muted">{step.name}</div>
              <div className={step.changed ? 'text-warn' : ''}>{step.text}</div>
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-3 border-t border-border pt-2.5 text-xs text-muted">{summary(item, out)}</p>
    </div>,
    document.body,
  )
}

// --- the controls -------------------------------------------------------------------------

/** Casting (where it's available): the TV it's on, or pick one. */
function BarCast() {
  const cast = useCast()
  if (!cast.available) return null
  return (
    <IconButton
      label={cast.connected ? `Stop casting to ${cast.device ?? 'the TV'}` : 'Cast'}
      tip={cast.connected ? `Casting to ${cast.device ?? 'a TV'}: stop` : 'Play it on a TV (Chromecast)'}
      pressed={cast.connected}
      className={cast.connected ? 'text-accent' : ''}
      onClick={() => (cast.connected ? stopCasting() : void startCasting().catch(() => undefined))}
    >
      <Icon d="M2 16a5 5 0 0 1 5 5M2 12a9 9 0 0 1 9 9M2 8.5V6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6M2 20h.01" />
    </IconButton>
  )
}

function IconButton({
  label,
  tip,
  onClick,
  pressed,
  disabled = false,
  className = '',
  children,
}: {
  label: string
  tip?: string
  onClick: () => void
  pressed?: boolean
  disabled?: boolean
  className?: string
  children: ReactNode
}) {
  return (
    <Tooltip content={tip ?? label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={pressed}
        aria-disabled={disabled || undefined}
        onClick={() => !disabled && onClick()}
        className={`relative flex size-9 items-center justify-center rounded-full transition-colors ${
          disabled ? 'cursor-not-allowed text-muted opacity-40' : `hover:bg-surface-2 ${pressed ? 'text-accent' : 'text-muted hover:text-text'}`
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
      <IconButton
        label="Previous"
        tip={player.station && !player.station.rules.back ? 'No going back on this station' : 'Previous (or back to the start)'}
        disabled={Boolean(player.station && !player.station.rules.back)}
        onClick={previous}
      >
        <Icon d="M19 20 9 12l10-8v16ZM5 19V5" />
      </IconButton>
      <Tooltip content={busy ? 'Pause' : 'Play'}>
        <button
          type="button"
          aria-label={busy ? 'Pause' : 'Play'}
          onClick={toggle}
          className="mx-1 flex size-11 items-center justify-center rounded-full bg-accent text-on-accent transition-transform hover:bg-accent-strong hover:scale-105"
        >
          <PlayPauseGlyph busy={busy} />
        </button>
      </Tooltip>
      <IconButton
        label="Next"
        tip={player.station && !player.station.rules.skip ? 'No skipping on this station' : 'Next'}
        disabled={Boolean(player.station && !player.station.rules.skip)}
        onClick={next}
      >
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

/** The song's curve along the bar's top edge (above and below it, as in now playing): played
 * in the accent colour; taller under the pointer. */
function BarCurve({ curve, done, hot }: { curve: string; done: number; hot: boolean }) {
  const clip = useId()
  return (
    <svg
      viewBox="0 0 1000 2"
      preserveAspectRatio="none"
      className={`pointer-events-none absolute inset-x-0 top-0 w-full -translate-y-1/2 transition-[height] duration-150 animate-[np-curve_.5s_cubic-bezier(.2,.8,.2,1)] ${hot ? 'h-6' : 'h-3.5'}`}
      aria-hidden
    >
      <defs>
        <clipPath id={clip}>
          <rect width={Math.min(1, done) * 1000} height={2} />
        </clipPath>
      </defs>
      <path d={curve} className="fill-text/25" />
      <path d={curve} clipPath={`url(#${clip})`} className="fill-accent" />
    </svg>
  )
}

/** The progress line's hit area along the bar's top edge (the line itself is the frame's):
 * the line grows under the pointer and shows the times; press anywhere on it, or drag, to
 * move through the song; arrow keys too. */
function Progress({ player, onHot }: { player: PlayerState; onHot: (hot: boolean) => void }) {
  const line = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<number | null>(null)
  const [drag, setDrag] = useState<number | null>(null)
  const length = player.duration
  const shown = drag ?? player.position
  const at = (e: { clientX: number }) => {
    const r = line.current!.getBoundingClientRect()
    return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * length
  }
  const down = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!length || e.button !== 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    setDrag(at(e))
    if (length) seek(at(e))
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
      className="absolute inset-x-0 -top-2 h-4 cursor-pointer touch-none"
      onPointerEnter={() => onHot(true)}
      onPointerDown={down}
      onPointerMove={(e) => {
        setHover(at(e))
        if (drag !== null) {
          setDrag(at(e))
          seek(at(e))
        }
      }}
      onPointerUp={() => setDrag(null)}
      onPointerCancel={() => setDrag(null)}
      onPointerLeave={() => {
        setHover(null)
        if (drag === null) onHot(false)
      }}
      onKeyDown={(e) => {
        if (e.key === 'ArrowRight') seek(player.position + 5)
        if (e.key === 'ArrowLeft') seek(player.position - 5)
      }}
    >
      {hover !== null && length > 0 && (
        // Where a click would go: a ball, as the volume's.
        <span
          data-testid="hover-mark"
          className="pointer-events-none absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-accent shadow"
          style={{ left: `${(hover / length) * 100}%` }}
        />
      )}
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

/** A passing word ("MOAR! … plays next"), over the bar. */
function NoteLine({ text, mini }: { text: string; mini: boolean }) {
  return (
    <div role="status" className={`absolute bottom-full mb-3 flex max-w-md items-center rounded-full border border-border bg-surface-2 px-3 py-1.5 text-xs shadow-lg ${mini ? 'left-0' : 'left-4'}`}>
      <span className="truncate">{text}</span>
    </div>
  )
}

function ErrorLine({ text, mini, alone = false }: { text: string; mini: boolean; alone?: boolean }) {
  return (
    <div
      role="status"
      className={`${alone ? '' : 'absolute bottom-full mb-3'} flex max-w-md items-center gap-2 rounded-full border border-border bg-surface-2 px-3 py-1.5 text-xs text-warn shadow-lg ${mini ? 'left-0' : 'left-4'}`}
    >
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
  // (Saved sessions are in Play's sidebar.)
  const { sidebar } = usePlayerSettings()
  const box = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node) && !list.current?.contains(e.target as Node)) setOpen(false)
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  // A station's rules: only the next song (once this one's halfway through), or nothing ahead.
  const shows = player.station?.rules.queue ?? 'shown'
  const halfway = player.duration > 0 && player.position >= player.duration / 2
  const before = player.items.slice(Math.max(0, player.index - 12), player.index)
  const ahead = player.items.slice(player.index + 1, player.index + 13)
  const after = shows === 'shown' ? ahead : shows === 'next' && halfway ? ahead.slice(0, 1) : []
  const left = shows === 'shown' ? player.total - player.index - 1 - after.length : 0
  const hiddenLine =
    shows === 'hidden' ? 'Nothing ahead shows on this station' : shows === 'next' && !halfway ? 'The next song shows halfway through this one' : null
  return (
    <div ref={box} className="relative">
      <IconButton label="Queue" tip="What's playing next" pressed={open} onClick={() => setOpen((o) => !o)}>
        <Icon d="M3 6h13M3 12h13M3 18h9M19 14v7M16 18l3 3 3-3" />
      </IconButton>
      {open &&
        // (In the page, not the bar: the bar's blur would keep it inside the bar.)
        createPortal(
        <div ref={list} className="fixed bottom-[86px] right-4 z-40 max-h-[60vh] w-80 overflow-y-auto rounded-xl border border-border bg-surface p-2 shadow-2xl">
          {player.label && <div className="px-2 pb-1 pt-1 text-xs font-semibold uppercase tracking-wider text-muted">{player.label}</div>}
          <ol>
            {before.map((x) => (
              <QueueRow key={x.item_id} serverId={player.serverId!} item={x} faded moar={player.moar.includes(x.item_id)} />
            ))}
            <QueueRow serverId={player.serverId!} item={player.items[player.index]} now moar={player.moar.includes(player.items[player.index].item_id)} />
            {after.map((x) => (
              <QueueRow key={x.item_id} serverId={player.serverId!} item={x} dj={player.dj.includes(x.item_id)} moar={player.moar.includes(x.item_id)} />
            ))}
          </ol>
          {left > 0 && <p className="px-2 pt-2 text-xs text-muted">And {left} more</p>}
          {hiddenLine && <p className="px-2 pt-2 text-xs text-muted">{hiddenLine}</p>}
          {player.station && shows === 'shown' && <p className="px-2 pt-2 text-xs text-muted">The DJ picks more as it goes</p>}
          {sidebar && <SaveSession serverId={player.serverId!} onSaved={() => setOpen(false)} />}
        </div>,
          document.body,
        )}
    </div>
  )
}

/** "Save this session": what's playing, for later (Play's sidebar, a week); the music stops. */
function SaveSession({ serverId, onSaved }: { serverId: number; onSaved: () => void }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  return (
    <div className="sticky -bottom-2 -mx-2 -mb-2 mt-2 border-t border-border bg-surface p-2">
      <button
        type="button"
        disabled={busy}
        onClick={async () => {
          setBusy(true)
          try {
            await saveThisSession()
            onSaved()
          } catch (error) {
            showError(errorMessage(error))
          } finally {
            setBusy(false)
            void qc.invalidateQueries({ queryKey: sessionKeys.all(serverId) })
          }
        }}
        className="flex w-full items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-muted hover:bg-surface-2 hover:text-text disabled:opacity-60"
      >
        <Icon d="M5 3h11l3 3v15H5zM8 3v5h7M8 21v-6h8v6" />
        Save this session
      </button>
    </div>
  )
}

function QueueRow({ serverId, item, now = false, faded = false, dj = false, moar = false }: { serverId: number; item: QueueItem; now?: boolean; faded?: boolean; dj?: boolean; moar?: boolean }) {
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
        {dj && (
          <Tooltip content="Put in by the DJ, to lead the way">
            <span className="shrink-0 rounded border border-border px-1 text-[10px] text-muted">DJ</span>
          </Tooltip>
        )}
        {moar && <span className="shrink-0 rounded border border-border px-1 text-[10px] text-muted">MOAR!</span>}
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
