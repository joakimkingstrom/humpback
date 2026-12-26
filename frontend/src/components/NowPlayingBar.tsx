import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react'
import { createPortal } from 'react-dom'
import { Link, useLocation } from 'react-router'
import { menuProps } from '../player/quickMenu'
import { usePlayerSettings, useSetPreferences } from '../api/hooks'
import { BUILD_VERSION, isStaging } from '../version'
import { imageUrl } from '../api/library'
import { useLevels, type QueueItem } from '../api/player'
import { heights, rise } from '../player/levels'
import { lineStops, soundBars, type SoundBar } from '../player/soundCurve'
import { useSoundCurves } from '../api/sonic'
import { SoundBars } from './SoundBars'
import { useEqualiser } from '../player/equaliser'
import {
  browserPlays,
  cycleRepeat,
  dismissError,
  equalised,
  levelOfTrack,
  restore,
  stop,
  streamTarget,
  radioLike,
  usePlayer,
  type PlayerState,
  setItemRating,
} from '../player/engine'
import { formatLabel } from '../player/format'
import { RateStars } from './RateStars'
import { openNowPlaying } from '../player/nowPlaying'
import { grade, GRADE_PILL, signalPath, summary } from '../player/signalPath'
import {
  BAR_HEIGHT,
  between,
  curve,
  geometry,
  linePoints,
  MINI_SIZES,
  playedPath,
  trackPath,
  type Geometry,
  type MiniSize,
} from '../player/shape'
import { pinQueue, showInfo, showQueue, usePanels } from '../player/sidePanels'
import { BetterCopyButton, BetterCopyDialog } from './BetterCopy'
import { useLidarrAvailable } from '../api/lidarr'
import { QueueList } from './QueuePanel'
import { CastButton } from './CastButton'
import { modeFor } from '../player/mode'
import { next, previous, seek, setVolume, toggle, toggleMute, toggleShuffle, useControlled, useShownPlayer } from '../player/playingOn'
import { PlayingOnButton } from './PlayingOn'
import { nextTip, useLongPress } from './longPress'
import { DjButton } from './StationTuner'
import { MoarButton } from './Moar'
import { Tooltip } from './Tooltip'
import { barGlass } from './looks'
import { CarryOnOffer } from './CarryOn'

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
  const player = useShownPlayer()
  useEffect(() => void restore(), [])
  const [mini, setMini] = useMiniPlayer()
  const item = player.items[player.index] ?? null
  const playing = Boolean(item) && player.libraryId !== null
  // In Play (or controlling another player), the bar stays with nothing playing: its Play on
  // button is how to reach your other players.
  const inPlay = modeFor(useLocation().pathname) === 'play'
  const controlling = useControlled() !== null
  const idle = !playing && (inPlay || controlling)
  // What's fixed at the foot of the page (the background's button) moves up above the bar.
  const barShown = (playing || idle) && !mini
  useEffect(() => {
    document.documentElement.style.setProperty('--np-bottom', barShown ? `${BAR_HEIGHT}px` : '0px')
    return () => document.documentElement.style.setProperty('--np-bottom', '0px')
  }, [barShown])
  if (idle) {
    return (
      <>
        <CarryOnOffer />
        {!mini && <div className="h-[76px] shrink-0 max-md:hidden" aria-hidden />}
        {mini ? <IdleMini size={mini} setMini={setMini} error={player.error} /> : <IdleBar setMini={setMini} error={player.error} />}
      </>
    )
  }
  if (!item || player.libraryId === null) {
    // Nothing playing (a radio that couldn't start, say): the message on its own.
    return (
      <>
        {player.error && (
          <div className="fixed bottom-4 left-4 z-30 max-md:hidden">
            <ErrorLine text={player.error} mini alone />
          </div>
        )}
        <CarryOnOffer />
      </>
    )
  }
  return (
    <>
      <CarryOnOffer />
      <div className={`shrink-0 max-md:hidden ${mini ? '' : 'h-[76px]'}`} aria-hidden />
      <Frame player={player} item={item} mini={mini} setMini={setMini} />
    </>
  )
}

/** The bar with nothing playing: an empty cover, Play on, and the mini player. */
function IdleBar({ setMini, error }: { setMini: (on: boolean) => void; error: string | null }) {
  return (
    <section aria-label="Nothing playing" className="np-in fixed inset-x-0 bottom-0 z-30 max-md:hidden" style={{ height: BAR_HEIGHT }}>
      <div className={`pop-bar ${barGlass} absolute inset-0 border-t border-border pb-[env(safe-area-inset-bottom)]`}>
        <div className="flex h-[76px] items-center gap-3 pl-2.5 pr-4">
          <div className="flex size-14 shrink-0 items-center justify-center rounded-md bg-surface-2 text-muted">
            <Icon d="M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z" className="size-6" />
          </div>
          <p className="text-sm text-muted">Nothing playing</p>
          <div className="flex flex-1 items-center justify-end gap-1">
            <PlayingOnButton />
            <IconButton label="Mini player" tip="Mini player" onClick={() => setMini(true)}>
              <Icon d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7" />
            </IconButton>
          </div>
        </div>
      </div>
      {error && <ErrorLine text={error} mini={false} />}
    </section>
  )
}

/** The mini player with nothing playing (it stays as it was chosen): an empty cover; hover it
 * for Play on, or to go back to the bar. */
function IdleMini({ size, setMini, error }: { size: MiniSize; setMini: (on: boolean) => void; error: string | null }) {
  const s = MINI_SIZES[size]
  return (
    <section
      aria-label="Nothing playing"
      className="np-in group/mini fixed bottom-4 left-4 z-30 rounded-xl bg-surface-2 text-muted shadow max-md:hidden"
      style={{ width: s, height: s }}
    >
      <div className="flex size-full items-center justify-center">
        <Icon d="M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z" className="size-6" />
      </div>
      <div className="absolute inset-0 flex items-center justify-center rounded-xl bg-black/35 opacity-0 transition-opacity group-hover/mini:opacity-100 focus-within:opacity-100">
        <PlayingOnButton round />
        <Tooltip content="Back to the bar" className="absolute right-1 top-1">
          <button
            type="button"
            aria-label="Back to the bar"
            onClick={() => setMini(false)}
            className="flex size-6 items-center justify-center rounded-full bg-black/50 text-white"
          >
            <Icon d="M15 3h6v6M21 3l-7 7" className="size-3.5" />
          </button>
        </Tooltip>
      </div>
      {error && <ErrorLine text={error} mini />}
    </section>
  )
}

const MINI_KEY = 'humpback-mini-player'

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

function Frame({
  player,
  item,
  mini,
  setMini,
}: {
  player: PlayerState
  item: QueueItem
  mini: MiniSize | null
  setMini: (on: boolean) => void
}) {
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
  const [moving, setMoving] = useState(false) // (growing out of the mini player, or into it)
  const [hot, setHot] = useState(false) // the progress line under the pointer

  const frac = player.duration ? player.position / player.duration : 0
  // The song's curve along the top edge, as in now playing, while the pointer's on it (else the
  // plain line, as in the mini player's ring, and while there's no curve).
  const levels = useLevels(player.libraryId, item.item_key)
  const curve = useMemo(() => rise(heights(levels.data ?? []), 1000), [levels.data])
  // (Beta, when it's turned on and the track's been analysed: the sound curve's bars.)
  const sound = useSoundCurves(player.libraryId, item.item_key)
  const bars = useMemo(() => soundBars(levels.data ?? [], sound), [levels.data, sound])
  // (Not while the bar grows out of the mini player: the curve is drawn for the whole bar.)
  const curvable = Boolean(curve) && !isMini && !mini && !moving
  const curved = curvable && hot
  // (With the sound curve's bars, the line takes their colours too, faded from one to the
  // next: what's to come faint, as the bars are. Not in the mini player, whose line curls.)
  const stops = useMemo(() => (bars.length ? lineStops(sound) : []), [bars.length, sound])
  const colourLine = stops.length > 0 && !isMini && !mini && !moving
  const lineColours = useId()
  const gradient = useRef<SVGLinearGradientElement>(null)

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
    gradient.current?.setAttribute('x2', String(g.w)) // (the line runs from 0 to the bar's width)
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
    setMoving(true)
    let raf = 0
    const start = performance.now()
    const step = (now: number) => {
      const i = Math.min(MOVE.length - 1, Math.floor(now - start))
      paint(between(from, to, MOVE[i]))
      if (i < MOVE.length - 1) raf = requestAnimationFrame(step)
      else {
        setIsMini(Boolean(mini))
        setMoving(false)
      }
    }
    raf = requestAnimationFrame(step)
    return () => {
      cancelAnimationFrame(raf)
      setMoving(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mini])

  // The line's colours run its length (from then on, paint keeps them to it).
  useLayoutEffect(() => {
    if (colourLine && shape.current) gradient.current?.setAttribute('x2', String(shape.current.w))
  }, [colourLine])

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
  const src = imageUrl(player.libraryId!, item.thumb, 320)
  // (Controlling another player: MOAR!, the DJ, scrobbling and casting are this one's.)
  const remote = useControlled() !== null
  return (
    <section
      ref={frame}
      aria-label="Now playing"
      className="np-in fixed z-30 max-md:hidden"
      style={{ left: 0, bottom: 0, width: '100%', height: BAR_HEIGHT }}
    >
      <div
        ref={clip}
        className={`pop-bar ${barGlass} absolute inset-0 overflow-hidden border-t border-border pb-[env(safe-area-inset-bottom)]`}
      >
        <div ref={parts} className="absolute left-[78px] top-0 flex h-[76px] items-center gap-4 pr-4">
          <SongText item={item} libraryId={player.libraryId} />
          <Controls player={player} />
          <div className="flex flex-1 items-center justify-end gap-1">
            {!remote && (
              <>
                <MoarButton className="mr-2" />
                <DjButton />
                <HistoryButton />
              </>
            )}
            <QueueButton player={player} />
            <InfoButton />
            <PlayingOnButton />
            {!remote && <CastButton />}
            <Volume player={player} />
            <IconButton label="Mini player" tip="Mini player" onClick={() => setMini(true)}>
              <Icon d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7" />
            </IconButton>
          </div>
        </div>
      </div>
      <div
        ref={cover}
        data-np-cover
        className="pop-thumb group/mini absolute overflow-hidden bg-surface-2 shadow"
        style={{ left: 10, top: 10, width: 56, height: 56 }}
      >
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
              <button
                type="button"
                aria-label={busy ? 'Pause' : 'Play'}
                onClick={toggle}
                className="flex size-10 items-center justify-center rounded-full bg-white/90 text-black"
              >
                <PlayPauseGlyph busy={busy} />
              </button>
            </Tooltip>
            <Tooltip content="Back to the bar" className="absolute right-1 top-1">
              <button
                type="button"
                aria-label="Back to the bar"
                onClick={() => setMini(false)}
                className="flex size-6 items-center justify-center rounded-full bg-black/50 text-white"
              >
                <Icon d="M15 3h6v6M21 3l-7 7" className="size-3.5" />
              </button>
            </Tooltip>
          </div>
        )}
      </div>
      <svg
        className={`pointer-events-none absolute left-0 top-0 overflow-visible ${hot ? 'np-hot' : ''} ${curved ? 'np-curved' : ''}`}
        width="1"
        height="1"
        aria-hidden
      >
        {colourLine && (
          <defs>
            <linearGradient ref={gradient} id={lineColours} gradientUnits="userSpaceOnUse" x1={0} x2={0} y1={0} y2={0}>
              {stops.map((x) => (
                <stop key={x.offset} offset={x.offset} stopColor={x.colour} />
              ))}
            </linearGradient>
          </defs>
        )}
        <path
          ref={track}
          className="np-track"
          data-colours={colourLine || undefined}
          fill="none"
          strokeLinecap="round"
          strokeLinejoin="round"
          style={colourLine ? { stroke: `url(#${lineColours})`, strokeOpacity: 0.38 } : undefined}
        />
        <path
          ref={played}
          className="np-played"
          fill="none"
          strokeLinecap="round"
          strokeLinejoin="round"
          style={colourLine ? { stroke: `url(#${lineColours})` } : undefined}
        />
      </svg>
      {curvable && curve && <BarCurve key={item.item_id} curve={curve} bars={bars} stops={stops} done={frac} hot={hot} />}
      {!isMini && !mini && <Progress player={player} onHot={setHot} />}
      {player.error ? (
        <ErrorLine text={player.error} mini={Boolean(mini)} />
      ) : (
        player.note && <NoteLine text={player.note} action={player.noteAction} mini={Boolean(mini)} />
      )}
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

/** The track's title over its artist and album (links to them); to their right its stars (as
 * tall as MOAR!), and its format after them: those only while the words fit beside them (on a
 * narrower window, or a longer title, they make way rather than cut the words short). */
function SongText({ item, libraryId }: { item: QueueItem; libraryId: number | null }) {
  const stars = libraryId !== null && (
    <RateStars
      libraryId={libraryId}
      itemKey={item.item_key}
      value={item.user_rating}
      label={`Rate ${item.title}`}
      size="size-6"
      onRated={(r) => setItemRating(item.item_key, r)}
    />
  )
  const link = 'hover:text-text hover:underline'
  const root = useRef<HTMLDivElement>(null)
  const words = useRef<HTMLDivElement>(null)
  const extras = useRef<HTMLDivElement>(null)
  // (How wide the stars and the format were when last shown: room is kept for them by that.)
  const extrasWidth = useRef(0)
  const [roomy, setRoomy] = useState(true)
  useLayoutEffect(() => {
    const fit = () => {
      const box = root.current
      const text = words.current
      if (!box || !text) return
      if (extras.current) extrasWidth.current = extras.current.offsetWidth
      const lines = [...text.children] as HTMLElement[]
      const need = Math.max(0, ...lines.map((l) => l.scrollWidth)) + (extrasWidth.current ? extrasWidth.current + 12 : 0)
      setRoomy(need <= box.clientWidth)
    }
    fit()
    const watch = typeof ResizeObserver === 'function' ? new ResizeObserver(fit) : null
    if (root.current) watch?.observe(root.current)
    return () => watch?.disconnect()
  }, [item.item_id, item.title, item.artist, item.album, item.year, roomy])
  return (
    <div ref={root} className="flex min-w-0 flex-1 items-center gap-3">
      {/* (As wide as its words: the stars and the format follow right after them.) */}
      <div ref={words} className="min-w-0">
        <div
          className="truncate text-sm font-semibold"
          {...(libraryId !== null
            ? menuProps({
                kind: 'song',
                libraryId,
                key: item.item_key,
                title: item.title,
                artist: item.artist,
                album: item.album,
                albumKey: item.album_item_key,
                artistKey: item.artist_item_key,
                thumb: item.thumb,
                queueItem: item.item_id,
              })
            : {})}
        >
          {item.title}
        </div>
        <div className="truncate text-xs text-muted">
          {item.artist_item_key ? (
            <Link
              to={`/library/artists/${item.artist_item_key}`}
              className={link}
              {...(libraryId !== null
                ? menuProps({ kind: 'artist', libraryId, key: item.artist_item_key, title: item.artist ?? 'Artist' })
                : {})}
            >
              {item.artist}
            </Link>
          ) : (
            item.artist
          )}
        </div>
        {item.album && (
          <div className="truncate text-xs text-muted">
            <>
              {item.album_item_key ? (
                <Link
                  to={`/library/albums/${item.album_item_key}`}
                  className={link}
                  {...(libraryId !== null
                    ? menuProps({
                        kind: 'album',
                        libraryId,
                        key: item.album_item_key,
                        title: item.album,
                        artist: item.artist,
                        artistKey: item.artist_item_key,
                        thumb: item.thumb,
                      })
                    : {})}
                >
                  {item.album}
                </Link>
              ) : (
                item.album
              )}
              {item.year != null && ` (${item.year})`}
            </>
          </div>
        )}
      </div>
      {roomy && (
        <div ref={extras} className="flex shrink-0 items-center gap-3">
          {stars && <span className="inline-flex">{stars}</span>}
          <FormatBadge item={item} />
          <FriendBadge item={item} />
        </div>
      )}
    </div>
  )
}

/** A track from a friend's library says so, beside its format (in the bar and in now
 * playing); the tooltip says whose. */
export function FriendBadge({ item, big = false }: { item: QueueItem; big?: boolean }) {
  if (!item.friend) return null
  return (
    <Tooltip content={`From ${item.friend}, a paired server`} className="shrink-0">
      <span
        className={`rounded border-[1.5px] border-accent/50 bg-accent/10 px-1.5 py-px font-semibold tracking-wide text-accent ${big ? 'text-[11px] leading-[17px]' : 'text-[10px]'}`}
      >
        Playing from friends’ library
      </span>
    </Tooltip>
  )
}

/** The file's format; a click shows the signal path (in the bar and in now playing). */
export function FormatBadge({ item, big = false }: { item: QueueItem; big?: boolean }) {
  const player = usePlayer()
  // (The signal path is this player's: not for a track another plays.)
  const remote = useControlled() !== null
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [copying, setCopying] = useState(false)
  const open = anchor !== null
  const label = formatLabel(item)
  // A quality upgrade of the album, through Lidarr: admins, for the library's own albums.
  const lidarr = useLidarrAvailable()
  const libraryId = player.libraryId
  const albumKey = item.album_item_key
  const better = lidarr && !item.friend && libraryId !== null && albumKey !== null
  useEqualiser() // (drawn again when it's changed)
  if (!label || remote) return null
  // Its border says how good what reaches the speakers is (green: lossless as it is; blue:
  // that, levelled or equalised; yellow: lossless but resampled or converted; orange: lossy).
  const out = { ...outputOf(), volume: player.volume, muted: player.muted }
  const target = streamTarget(item)
  const level = levelOfTrack(item)
  const eq = equalised()
  const how = summary(item, out, target, browserPlays(item), level, eq)
  return (
    <>
      <Tooltip content={`Signal path · ${how}`} className="shrink-0">
        <button
          type="button"
          aria-expanded={open}
          aria-haspopup="dialog"
          onClick={(e) => setAnchor(open ? null : e.currentTarget)}
          data-grade={grade(item, out, target, level !== null || eq)}
          className={`rounded border-[1.5px] px-1.5 py-px font-semibold tracking-wide tabular-nums ${big ? 'text-[11px] leading-[17px]' : 'text-[10px]'} ${
            GRADE_PILL[grade(item, out, target, level !== null || eq)]
          } ${open ? 'text-text' : 'text-muted hover:text-text'}`}
        >
          {label}
        </button>
      </Tooltip>
      {anchor && (
        <SignalPathPanel
          item={item}
          anchor={anchor}
          onClose={() => setAnchor(null)}
          onBetterCopy={
            better
              ? () => {
                  setAnchor(null)
                  setCopying(true)
                }
              : null
          }
        />
      )}
      {/* (Beside the panel, not in it: the panel closes on a click outside it.) */}
      {copying && better && (
        <BetterCopyDialog
          libraryId={libraryId}
          albumKey={albumKey}
          album={item.album ?? item.title}
          artist={item.artist}
          onClose={() => setCopying(false)}
        />
      )}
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

function SignalPathPanel({
  item,
  anchor,
  onClose,
  onBetterCopy,
}: {
  item: QueueItem
  anchor: HTMLElement | null
  onClose: () => void
  /** Admins with Lidarr: a quality upgrade of the album. */
  onBetterCopy: (() => void) | null
}) {
  const player = usePlayer()
  const box = useRef<HTMLDivElement>(null)
  const out = { ...outputOf(), volume: player.volume, muted: player.muted }
  const target = streamTarget(item)
  const level = levelOfTrack(item)
  useEqualiser()
  const eq = equalised()
  const steps = signalPath(item, out, target, level, eq)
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
      className="fixed z-50 w-80 rounded-xl border border-border glass bg-surface p-4 text-sm shadow-2xl"
      style={{ visibility: 'hidden', left: 0, top: 0 }}
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-wider text-muted">Signal path</h2>
        {onBetterCopy && <BetterCopyButton onClick={onBetterCopy} />}
      </div>
      <ol className="relative space-y-3">
        <span className="absolute bottom-2 left-[5px] top-2 w-px bg-border" aria-hidden />
        {steps.map((step) => (
          <li key={step.name} className="relative flex gap-3">
            <span
              className={`relative mt-1 size-[11px] shrink-0 rounded-full border-2 border-surface ${step.changed ? 'bg-grade-good' : step.better ? 'bg-grade-improved' : 'bg-grade-best'}`}
              aria-hidden
            />
            <div className="min-w-0">
              <div className="text-xs text-muted">{step.name}</div>
              <div className={step.changed ? 'text-warn' : ''}>{step.text}</div>
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-3 border-t border-border pt-2.5 text-xs text-muted">{summary(item, out, target, browserPlays(item), level, eq)}</p>
    </div>,
    document.body,
  )
}

// --- the controls -------------------------------------------------------------------------

function IconButton({
  label,
  tip,
  onClick,
  onDoubleClick,
  onHold,
  pressed,
  disabled = false,
  className = '',
  children,
}: {
  label: string
  tip?: string
  onClick: (e?: ReactMouseEvent) => void
  onDoubleClick?: () => void
  /** A long press (Next's). */
  onHold?: () => void
  pressed?: boolean
  disabled?: boolean
  className?: string
  children: ReactNode
}) {
  const press = useLongPress((e) => !disabled && onClick(e), onHold && (() => !disabled && onHold()))
  return (
    <Tooltip content={tip ?? label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={pressed}
        aria-disabled={disabled || undefined}
        {...press}
        onDoubleClick={() => !disabled && onDoubleClick?.()}
        className={`relative flex size-9 items-center justify-center rounded-full transition-colors ${
          disabled
            ? 'cursor-not-allowed text-muted opacity-40'
            : `hover:bg-surface-2 ${pressed ? 'text-accent' : 'text-muted hover:text-text'}`
        } ${className}`}
      >
        {children}
      </button>
    </Tooltip>
  )
}

/** Whether what plays here goes into the listening history (and so to scrobbles): on
 * a staging build always there, to try things without them counting; elsewhere only while it's
 * off, so that's never forgotten (it's set in Settings → Play → Player). */
function HistoryButton() {
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  const on = settings.history
  if (on && !isStaging(BUILD_VERSION)) return null
  return (
    <IconButton
      label={on ? 'Scrobbling' : 'Not scrobbling'}
      tip={
        on
          ? 'What you play is scrobbled: added to your history and sent to your scrobble services. Click to listen in incognito mode.'
          : 'Not scrobbling: nothing played here goes into your history or your scrobble services. Click to scrobble again'
      }
      pressed={!on}
      onClick={() => save.mutate({ player: { ...settings, history: !on } })}
      className={on ? '' : '!text-warn'}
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
        <path d="M3 12a9 9 0 1 0 2.6-6.4M3 4v5h5M12 7v5l3 2" />
        {!on && <path d="M3 3l18 18" />}
      </svg>
    </IconButton>
  )
}

function Controls({ player }: { player: PlayerState }) {
  const settings = usePlayerSettings()
  // (Repeat and Stop are this player's own: not while controlling another.)
  const remote = useControlled() !== null
  const busy = player.status === 'playing' || player.status === 'loading'
  const repeatTip =
    player.repeat === 'off'
      ? player.radio
        ? 'Repeat this track'
        : 'Repeat'
      : player.repeat === 'all'
        ? 'Repeating all (click: just this track)'
        : 'Repeating this track (click: stop)'
  return (
    <div className="flex shrink-0 items-center gap-1">
      <IconButton
        label="Shuffle"
        tip={player.radio ? 'No shuffling on a radio: it chooses as it goes' : player.shuffled ? 'Shuffle: on' : 'Shuffle'}
        pressed={player.shuffled}
        disabled={player.radio}
        onClick={() => void toggleShuffle()}
      >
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
          className="pop-btn mx-1 flex size-11 items-center justify-center rounded-full bg-accent text-on-accent transition-transform hover:bg-accent-strong hover:scale-105"
        >
          <PlayPauseGlyph busy={busy} />
        </button>
      </Tooltip>
      <IconButton
        label="Next"
        tip={player.station && !player.station.rules.skip ? 'No skipping on this station' : nextTip(settings)}
        disabled={Boolean(player.station && !player.station.rules.skip)}
        onClick={() => next('click')}
        onHold={() => next('hold')}
      >
        <Icon d="m5 4 10 8-10 8V4ZM19 5v14" />
      </IconButton>
      {!remote && (
        <IconButton
          label="Repeat"
          tip={radioLike(player) ? 'No repeats on this station: it works like a real radio' : repeatTip}
          pressed={player.repeat !== 'off'}
          disabled={radioLike(player)}
          onClick={cycleRepeat}
        >
          <Icon d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3" />
          {player.repeat === 'one' && <span className="absolute text-[8px] font-bold">1</span>}
        </IconButton>
      )}
      {!remote && (
        <IconButton label="Stop and close the player" onClick={stop}>
          <svg viewBox="0 0 24 24" className="size-4" aria-hidden>
            <rect x="5" y="5" width="14" height="14" rx="1.5" fill="currentColor" />
          </svg>
        </IconButton>
      )}
    </div>
  )
}

function Icon({ d, className = 'size-[18px]' }: { d: string; className?: string }) {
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
      <path d={d} />
    </svg>
  )
}

// --- the progress line --------------------------------------------------------------------

/** The song's curve rising from the bar's top edge (one way: now playing's is mirrored):
 * played in the accent colour. It grows out of the line as the pointer comes onto it, and
 * sinks back into it the same way as the pointer leaves. With the sound curve (beta) on and
 * the track analysed, its bars in place of the plain curve, as in now playing. */
export function BarCurve({
  curve,
  bars = [],
  stops = [],
  done,
  hot,
}: {
  curve: string
  bars?: SoundBar[]
  stops?: { offset: number; colour: string }[]
  done: number
  hot: boolean
}) {
  const clip = useId()
  return (
    <svg
      viewBox="0 0 1000 1"
      preserveAspectRatio="none"
      data-testid="bar-curve"
      data-hot={hot || undefined}
      className={`pointer-events-none absolute inset-x-0 top-0 h-5 w-full origin-bottom -translate-y-full transition-[scale,opacity] duration-500 ease-[cubic-bezier(.2,.8,.2,1)] starting:scale-y-[.05] starting:opacity-0 motion-reduce:transition-none ${hot ? 'scale-y-100 opacity-100' : 'scale-y-[.05] opacity-0'}`}
      aria-hidden
    >
      <defs>
        <clipPath id={clip}>
          <rect width={Math.min(1, done) * 1000} height={1} />
        </clipPath>
      </defs>
      {bars.length > 0 ? (
        <SoundBars bars={bars} done={done} curve={curve} stops={stops} />
      ) : (
        <>
          <path d={curve} className="fill-text/25" />
          <path d={curve} clipPath={`url(#${clip})`} className="fill-accent" />
        </>
      )}
    </svg>
  )
}

/** The progress line's hit area along the bar's top edge (the line itself is the frame's):
 * the line grows under the pointer and shows the times; press anywhere on it, or drag, to
 * move through the song; arrow keys too. */
function Progress({ player, onHot }: { player: PlayerState; onHot: (hot: boolean) => void }) {
  // A station that can't be skipped can't be jumped ahead in either: the line only shows.
  const locked = Boolean(player.station && !player.station.rules.skip)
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
    if (!length || e.button !== 0 || locked) return
    e.currentTarget.setPointerCapture(e.pointerId)
    setDrag(at(e))
    if (length) seek(at(e))
  }
  return (
    <div
      ref={line}
      role="slider"
      tabIndex={0}
      aria-label="Where in the track"
      aria-valuemin={0}
      aria-valuemax={Math.round(length)}
      aria-valuenow={Math.round(shown)}
      aria-valuetext={`${clock(shown)} of ${clock(length)}`}
      aria-readonly={locked || undefined}
      className={`absolute inset-x-0 -top-2 h-4 touch-none ${locked ? 'cursor-default' : 'cursor-pointer'}`}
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
        // Where a click would go: a ball, as the volume's (a station that can't be skipped: where
        // it's playing, as it can't be moved).
        <span
          data-testid="hover-mark"
          className="pointer-events-none absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-surface bg-accent shadow"
          style={{ left: `${((locked ? Math.min(player.position, length) : hover) / length) * 100}%` }}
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

/** Where a passing word goes: over the bar at its right end; with the mini player (in the
 * bottom-left corner), in the bottom-right corner of the window. */
const NOTE_PLACE = (mini: boolean) => (mini ? 'fixed bottom-4 right-4 z-40' : 'absolute bottom-full right-4 mb-3')

/** A passing word ("MOAR! … plays next"). */
function NoteLine({ text, action, mini }: { text: string; action: { label: string; run: () => void } | null; mini: boolean }) {
  return (
    <div
      role="status"
      className={`${NOTE_PLACE(mini)} flex max-w-md items-center gap-2 rounded-full border border-border bg-surface-2 px-3 py-1.5 text-xs shadow-lg`}
    >
      <span className="truncate">{text}</span>
      {action && (
        <button type="button" onClick={action.run} className="shrink-0 font-semibold text-accent hover:underline">
          {action.label}
        </button>
      )}
    </div>
  )
}

function ErrorLine({ text, mini, alone = false }: { text: string; mini: boolean; alone?: boolean }) {
  return (
    <div
      role="status"
      className={`${alone ? '' : NOTE_PLACE(mini)} flex max-w-md items-center gap-2 rounded-full border border-border bg-surface-2 px-3 py-1.5 text-xs text-warn shadow-lg`}
    >
      <span className="truncate">{text}</span>
      <button type="button" onClick={dismissError} className="shrink-0 text-muted underline hover:text-text">
        OK
      </button>
    </div>
  )
}

// --- the queue ----------------------------------------------------------------------------

/** The queue: a click shows it (a popover, or beside the page once pinned); a double-click
 * pins it there. */
function QueueButton({ player }: { player: PlayerState }) {
  const [open, setOpen] = useState(false)
  const { queue } = usePanels()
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
  // Pinned, the popover gives way to the side.
  useEffect(() => {
    if (queue.pinned) setOpen(false)
  }, [queue.pinned])
  const side = queue.pinned && queue.shown
  const tip = side
    ? 'Hide the queue (it stays pinned)'
    : queue.pinned
      ? 'The queue (pinned to the side)'
      : 'What’s playing next (double-click to pin it to the side)'
  return (
    <div ref={box} className="relative">
      <IconButton
        label="Queue"
        tip={tip}
        pressed={open || side}
        onClick={(e) => {
          if ((e?.detail ?? 1) > 1) return // (the second click of a double-click pins it)
          if (queue.pinned) showQueue(!queue.shown)
          else setOpen((o) => !o)
        }}
        onDoubleClick={() => pinQueue(true)}
      >
        <Icon d="M3 6h13M3 12h13M3 18h9M19 14v7M16 18l3 3 3-3" />
      </IconButton>
      {open &&
        // (In the page, not the bar: the bar's blur would keep it inside the bar.)
        createPortal(
          <div
            ref={list}
            className="fixed bottom-[86px] right-4 z-40 max-h-[60vh] w-80 overflow-y-auto rounded-xl border border-border glass bg-surface p-2 shadow-2xl"
          >
            <QueueList player={player} pinned={false} onSaved={() => setOpen(false)} />
          </div>,
          document.body,
        )}
    </div>
  )
}

/** About and lyrics beside the page: a click opens it (it closes after 30 seconds); a
 * double-click pins it. */
function InfoButton() {
  const { info } = usePanels()
  const tip = info.shown
    ? `Hide About and lyrics${info.pinned ? ' (it stays pinned)' : ''}`
    : info.pinned
      ? 'About and lyrics (pinned)'
      : 'About and lyrics (double-click to pin it)'
  return (
    <IconButton
      label="About and lyrics"
      tip={tip}
      pressed={info.shown}
      onClick={(e) => {
        if ((e?.detail ?? 1) > 1) return
        showInfo(!info.shown)
      }}
      onDoubleClick={() => showInfo(true, true)}
    >
      <Icon d="M4 5h16v14H4zM14 5v14M7 9h4M7 12h4M7 15h2" />
    </IconButton>
  )
}

// --- the volume ---------------------------------------------------------------------------

function Volume({ player }: { player: PlayerState }) {
  const level = player.muted ? 0 : player.volume
  return (
    <div className="hidden items-center gap-1 sm:flex">
      <IconButton label={player.muted ? 'Unmute' : 'Mute'} onClick={toggleMute}>
        {level === 0 ? (
          <Icon d="M11 5 6 9H2v6h4l5 4V5ZM22 9l-6 6M16 9l6 6" />
        ) : (
          <Icon d="M11 5 6 9H2v6h4l5 4V5ZM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14" />
        )}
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
