import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from 'react'
import { useNavigate } from 'react-router'
import { usePlayerSettings, useSetPreferences } from '../api/hooks'
import { imageUrl, useAlbum } from '../api/library'
import { useLevels, type QueueItem } from '../api/player'
import { cycleRepeat, radioLike, type PlayerState, setItemRating } from '../player/engine'
import { useOffer } from '../player/carryOn'
import {
  jumpTo,
  nameOf,
  next,
  previous,
  seek,
  setVolume,
  start,
  toggle,
  toggleMute,
  toggleShuffle,
  useControlled,
  useShownPlayer,
} from '../player/playingOn'
import { PlayerIcon, PlayingOnButton } from './PlayingOn'
import { menuProps, type MenuTarget } from '../player/quickMenu'
import { formatLabel } from '../player/format'
import { RateStars } from './RateStars'
import { openKaraoke, type KaraokeMode } from '../player/karaoke'
import { heights, outline } from '../player/levels'
import { lineStops, soundBars } from '../player/soundCurve'
import { useSoundCurves } from '../api/sonic'
import { CurveLine } from './CurveLine'
import { SoundBars } from './SoundBars'
import { closeNowPlaying, setPanel, useNowPlayingView, type NowPlayingPanel } from '../player/nowPlaying'
import { QueueList } from './QueuePanel'
import { useWidth } from '../player/sidePanels'
import { nowPlayingLayout, useWindowSize } from '../player/nowPlayingLayout'
import { About, LyricsView, useLyrics } from './AboutLyrics'
import { FlagArea } from './Flag'
import { Sizer } from './Sizer'
import { backLine, seeded } from '../albumArt'
import { BroadcastButton, BroadcastDialog, BroadcastPanel } from './Broadcast'
import { useBroadcast, useCanBroadcast } from '../api/broadcasts'
import { CastButton } from './CastButton'
import { nextTip, useLongPress } from './longPress'
import { TvWindowButton } from './TvWindowButton'
import { DjButton } from './StationTuner'
import { MoarButton } from './Moar'
import { FormatBadge, FriendBadge } from './NowPlayingBar'
import { GRADE_PILL } from '../player/signalPath'
import { Tooltip } from './Tooltip'
import { scrollRowToTop } from './scrollToTop'
import { roundButton } from './looks'
import { PanelTabs } from './TabNav'

/**
 * Now playing, full screen (as in the Play mockup). It slides up from the bottom as the bar's
 * cover grows into the big one (and back down, the cover shrinking back into the bar). The big
 * cover on a blurred copy of itself; a click turns it over (or fades, a setting) to the track
 * list: the album's songs, or a radio's or playlist's queue; a click on a song plays it, off
 * one turns it back. The cover on the left or the right; the browser's full screen. About,
 * Lyrics and the queue in a panel from the right edge: lyrics follow the song by the line (or
 * the word), and a click on a line goes there; the queue shows beside the cover, not instead.
 */

const MS = 560

export function NowPlaying() {
  const view = useNowPlayingView()
  const player = useShownPlayer()
  const item = player.items[player.index] ?? null
  const [shown, setShown] = useState(false) // (stays while it slides away)
  if (view.open && !shown) setShown(true)
  useEffect(() => {
    if (!item && view.open) closeNowPlaying()
  }, [item, view.open])
  if (!shown || !item || player.libraryId === null) return null
  return (
    <NowPlayingScreen
      player={player}
      item={item}
      libraryId={player.libraryId}
      open={view.open}
      from={view.from}
      panel={view.panel}
      onGone={() => setShown(false)}
    />
  )
}

export function NowPlayingScreen({
  player,
  item,
  libraryId,
  open,
  from,
  panel,
  onGone,
  mini = false,
}: {
  player: PlayerState
  item: QueueItem
  libraryId: number
  open: boolean
  from: DOMRect | null
  panel: NowPlayingPanel | null
  onGone: () => void
  /** The mini window at its largest (pages/MiniPage.tsx): there from the start, and without what
   * only the window that plays can do. */
  mini?: boolean
}) {
  const root = useRef<HTMLDivElement>(null)
  const coverBox = useRef<HTMLDivElement>(null)
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  const remote = useControlled() !== null
  const offer = useOffer()
  const canBroadcast = useCanBroadcast()
  const onAir = Boolean(useBroadcast(libraryId, canBroadcast).data)
  const [starting, setStarting] = useState(false)
  // (No movement for those who'd rather not, or where the browser can't animate.)
  const still =
    mini || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true || typeof HTMLElement.prototype.animate !== 'function'
  const art = imageUrl(libraryId, item.thumb, 1200)

  // In: slides up while the bar's cover grows into the big one. Out: the other way round.
  useLayoutEffect(() => {
    const el = root.current
    const box = coverBox.current
    if (!el) return
    const easing = 'cubic-bezier(.2, .8, .2, 1)'
    // (The bar's picture is loaded already; the big one may not be yet.)
    const small = document.querySelector<HTMLImageElement>('[data-np-cover] img')?.src || art
    if (open) {
      if (still) return
      // Where the cover ends up, measured before the view starts moving.
      const to = box?.getBoundingClientRect()
      el.animate([{ transform: 'translateY(100%)' }, { transform: 'none' }], { duration: MS, easing })
      if (from && box && to && small) fly(from, to, small, box, easing)
    } else {
      if (still) return onGone()
      const bar = document.querySelector('[data-np-cover]')?.getBoundingClientRect()
      if (bar && box && small) fly(box.getBoundingClientRect(), bar, small, box, easing)
      el.animate([{ transform: 'none' }, { transform: 'translateY(100%)' }], { duration: MS, easing, fill: 'forwards' }).onfinish = onGone
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  // Esc: the panel first, then the view.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || document.fullscreenElement) return
      if (panel) setPanel(null)
      else closeNowPlaying()
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [panel])

  const right = settings.cover_side === 'right'
  // Swapping sides: the cover and the rest pass each other (the cover in front), as in the mockup.
  const infoBox = useRef<HTMLDivElement>(null)
  const swapFrom = useRef<DOMRect[] | null>(null)
  const swapSides = () => {
    if (!still && coverBox.current && infoBox.current)
      swapFrom.current = [coverBox.current.getBoundingClientRect(), infoBox.current.getBoundingClientRect()]
    save.mutate({ player: { ...settings, cover_side: right ? 'left' : 'right' } })
  }
  useLayoutEffect(() => {
    const before = swapFrom.current
    swapFrom.current = null
    if (!before) return
    ;[coverBox.current, infoBox.current].forEach((el, i) => {
      if (!el) return
      const a = before[i]
      const b = el.getBoundingClientRect()
      const [dx, dy] = [a.left - b.left, a.top - b.top]
      const front = i === 0
      el.style.zIndex = front ? '2' : '1'
      el.animate(
        [
          { transform: `translate(${dx}px, ${dy}px)` },
          { transform: `translate(${dx / 2}px, ${dy / 2 + (front ? 14 : -14)}px) scale(${front ? 1.05 : 0.9})`, offset: 0.5 },
          { transform: 'none' },
        ],
        { duration: 760, easing: 'cubic-bezier(.65, 0, .35, 1)' },
      ).onfinish = () => {
        el.style.zIndex = ''
      }
    })
  }, [right])

  // The panel slides out with what it showed (and shows nothing until it's first opened); its
  // width is dragged at its left edge.
  const pw = useWidth('np')
  // The cover, the gap and the track info's scale: in proportion on every window, and all
  // shrinking together (the room either side too) when the panel opens.
  const [ww, wh] = useWindowSize()
  const sizes = nowPlayingLayout(ww, wh, panel ? pw : 0)
  const swipe = useRef<{ x: number; y: number; open: boolean } | null>(null)
  const [shownTab, setShownTab] = useState(panel)
  if (panel && panel !== shownTab) setShownTab(panel)
  const fullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen()
    else void root.current?.requestFullscreen?.()
  }

  return (
    <div
      ref={root}
      role="dialog"
      aria-label="Now playing"
      aria-modal={!mini}
      className="np-full fixed inset-0 z-40 overflow-hidden text-text"
      onPointerDown={(e) => {
        // A swipe in from the right edge (a finger, or the mouse) opens About and lyrics; on
        // the panel, a swipe right closes it.
        if (e.button !== 0 || (e.target as HTMLElement).closest('button, a, input, [role=slider], [role=separator]')) return
        const fromEdge = window.innerWidth - e.clientX < 32
        const onPanel = Boolean(panel) && window.innerWidth - e.clientX < pw
        if (fromEdge || onPanel) swipe.current = { x: e.clientX, y: e.clientY, open: !panel }
      }}
      onPointerUp={(e) => {
        const sw = swipe.current
        swipe.current = null
        if (!sw) return
        const dx = e.clientX - sw.x
        if (Math.abs(e.clientY - sw.y) > Math.abs(dx)) return
        if (sw.open && dx < -60) setPanel('about')
        else if (!sw.open && dx > 60) setPanel(null)
      }}
    >
      <div className="absolute inset-0 -z-10 bg-bg" aria-hidden>
        {art && <img src={art} alt="" className="size-full scale-125 object-cover opacity-80 blur-[70px] saturate-125" />}
        <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_30%_40%,color-mix(in_srgb,var(--color-bg)_35%,transparent),color-mix(in_srgb,var(--color-bg)_78%,transparent))]" />
      </div>

      <div
        className="side-panel absolute top-4 z-20 flex gap-1 transition-[right] duration-500 ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none"
        style={{ right: panel ? pw + 16 : 'calc(var(--app-bar-right) + 16px)' }}
      >
        <Tucked>
          {/* (Karaoke, casting and the TV window are this player's: not while controlling another.) */}
          {!remote && !mini && <KaraokeButton libraryId={libraryId} item={item} />}
          {/* (Not from the mini window: it plays nothing itself.) */}
          <PlayingOnButton round offer={mini ? null : offer} />
          <VolumeButton player={player} />
          <RoundButton label={right ? 'The cover on the left' : 'The cover on the right'} onClick={swapSides}>
            <path d="M7 7h10M7 7l3-3M7 7l3 3M17 17H7M17 17l-3-3M17 17l-3 3" />
          </RoundButton>
          {!remote && !mini && <CastButton round />}
          {canBroadcast && !onAir && <BroadcastButton libraryId={libraryId} onStart={() => setStarting(true)} />}
          {!mini && (
            <RoundButton label="Full screen" onClick={fullscreen}>
              <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
            </RoundButton>
          )}
          {!remote && !mini && <TvWindowButton />}
        </Tucked>
        {/* (On air, it stays in sight.) */}
        {canBroadcast && onAir && <BroadcastButton libraryId={libraryId} onStart={() => setStarting(true)} />}
        {!mini && (
          <RoundButton label="Close now playing" onClick={closeNowPlaying}>
            <path d="m6 9 6 6 6-6" />
          </RoundButton>
        )}
      </div>

      {/* The cover and the track, centred in the room the panel leaves (not in the whole
          window: the track's row ran under the panel). On a window too small for both, the
          cover gives way before the row does. */}
      <div
        className="side-panel absolute inset-y-0 left-0 transition-[right] duration-500 ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none"
        style={{ right: panel ? pw : 0 }}
      >
        <div className={`flex h-full items-center justify-center px-10 ${right ? 'flex-row-reverse' : ''}`} style={{ gap: sizes.gap }}>
          <div
            ref={coverBox}
            className="relative aspect-square min-w-40 shrink transition-[width] duration-500 [perspective:1600px] motion-reduce:transition-none"
            style={{ width: sizes.cover }}
          >
            {/* (Turned over, it stays so as the next track plays, from any album.) */}
            <Cover libraryId={libraryId} item={item} art={art} player={player} mode={settings.track_list} />
          </div>
          <InfoScaled scale={sizes.info} box={infoBox}>
            <Info libraryId={libraryId} item={item} player={player} panel={panel} />
          </InfoScaled>
        </div>
      </div>

      <div
        className="side-panel absolute top-1/2 z-20 -translate-y-1/2 transition-[right] duration-500 ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none"
        style={{ right: panel ? pw : 0 }}
      >
        <Tooltip content={panel ? 'Close the panel' : 'About, lyrics, and the queue'}>
          <button
            type="button"
            aria-label={panel ? 'Close the panel' : 'About, lyrics, and the queue'}
            onClick={() => setPanel(panel ? null : 'about')}
            className="pop-tab flex h-16 w-7 items-center justify-center rounded-l-xl bg-surface/60 text-muted backdrop-blur hover:text-text"
          >
            <svg
              viewBox="0 0 24 24"
              className={`size-4 transition-transform ${panel ? 'rotate-180' : ''}`}
              fill="none"
              stroke="currentColor"
              strokeWidth={2.2}
              strokeLinecap="round"
              aria-hidden
            >
              <path d="m15 6-6 6 6 6" />
            </svg>
          </button>
        </Tooltip>
      </div>
      {shownTab && (
        <Panel
          libraryId={libraryId}
          item={item}
          player={player}
          tab={panel ?? shownTab}
          open={panel !== null}
          onBroadcast={canBroadcast ? () => setStarting(true) : null}
          saving={!mini}
        />
      )}
      {starting && <BroadcastDialog libraryId={libraryId} onClose={() => setStarting(false)} />}
    </div>
  )
}

/** A copy of the cover flying from one place to another (the big cover hidden meanwhile): put
 * where it ends, and moved there from where it starts. */
function fly(a: DOMRect, b: DOMRect, src: string, big: HTMLElement, easing: string) {
  const img = document.createElement('img')
  img.src = src
  Object.assign(img.style, {
    position: 'fixed',
    left: `${b.left}px`,
    top: `${b.top}px`,
    width: `${b.width}px`,
    height: `${b.height}px`,
    zIndex: '45',
    objectFit: 'cover',
    borderRadius: '12px',
    transformOrigin: '0 0',
    pointerEvents: 'none',
  })
  document.body.appendChild(img)
  big.style.visibility = 'hidden'
  const startAt = `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width})`
  img.animate([{ transform: startAt }, { transform: 'none' }], { duration: MS, easing, fill: 'forwards' }).onfinish = () => {
    img.remove()
    big.style.visibility = ''
  }
}

/** The volume, by the buttons at the top (as the mockup has none in the view): hovering shows
 * a slider under it, a click mutes or unmutes, and the arrow keys change it. */
/** Karaoke and sing-along: a microphone that opens either (or says why it can't: the song has
 * no timed lyrics). */
function KaraokeButton({ libraryId, item }: { libraryId: number; item: QueueItem }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const kind = useLyrics(libraryId, item.item_key).data?.kind
  const can = kind === 'word' || kind === 'synced'
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false)
    const key = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  const go = (mode: KaraokeMode) => {
    if (!can) return
    setOpen(false)
    openKaraoke(mode)
  }
  const choice = (mode: KaraokeMode, name: string, about: string, d: string) => (
    <button
      type="button"
      role="menuitem"
      aria-disabled={!can}
      onClick={() => go(mode)}
      className={`grid w-full grid-cols-[34px_1fr] gap-x-2.5 gap-y-0.5 rounded-[10px] p-2.5 text-left ${can ? 'hover:bg-surface-2' : 'cursor-default opacity-45'}`}
    >
      <span className="row-span-2 grid size-[34px] place-items-center rounded-[9px] bg-surface-2 text-accent">
        <svg
          viewBox="0 0 24 24"
          className="size-5"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d={d} />
        </svg>
      </span>
      <b className="font-semibold">{name}</b>
      <span className="text-[12.5px] leading-snug text-muted">{about}</span>
    </button>
  )
  return (
    <div ref={box} className="relative">
      <RoundButton label="Karaoke and sing-along" onClick={() => setOpen(!open)}>
        <path d="M12 2.5a3 3 0 0 1 3 3v5.5a3 3 0 0 1-6 0V5.5a3 3 0 0 1 3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4M8.5 21.5h7" />
      </RoundButton>
      {open && (
        <div
          role="menu"
          aria-label="Karaoke and sing-along"
          className="absolute right-0 top-12 w-80 rounded-[14px] border border-border bg-surface/95 p-1.5 shadow-[0_20px_60px_rgba(0,0,0,.5)] backdrop-blur-md"
        >
          {choice(
            'karaoke',
            'Karaoke',
            `Full screen, two lines at a time; ${kind === 'synced' ? 'each line fills as it’s sung (this track is timed by the line)' : 'each word fills as it’s sung'}. The covers pan behind.`,
            'M12 2.5a3 3 0 0 1 3 3v5.5a3 3 0 0 1-6 0V5.5a3 3 0 0 1 3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4M8.5 21.5h7',
          )}
          {choice(
            'sing',
            'Sing along',
            'Full screen, with scrolling lyrics and the current line lit up.',
            'M4 6h10M4 11h14M4 16h8M18 14v6M18 20a2 2 0 1 1-2-2',
          )}
          {!can && (
            <p className="mx-2.5 mb-1.5 mt-1 rounded-lg bg-white/5 px-2.5 py-2 text-xs text-muted">
              {kind === undefined
                ? 'Looking for its lyrics…'
                : `${item.title} has no timed lyrics (none at all, or only plain ones), so there’s nothing to sing along to.`}
            </p>
          )}
        </div>
      )}
    </div>
  )
}

/** Casting to a TV (in Chrome, with a Chromecast about): pick one, or stop. */
function VolumeButton({ player }: { player: PlayerState }) {
  const [open, setOpen] = useState(false)
  const level = player.muted ? 0 : player.volume
  const icon =
    level === 0
      ? 'M11 5 6 9H2v6h4l5 4V5ZM22 9l-6 6M16 9l6 6'
      : level < 0.5
        ? 'M11 5 6 9H2v6h4l5 4V5ZM15.5 8.5a5 5 0 0 1 0 7'
        : 'M11 5 6 9H2v6h4l5 4V5ZM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14'
  return (
    <div
      className="relative"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
      onFocus={() => setOpen(true)}
      onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOpen(false)}
    >
      <button
        type="button"
        aria-label={player.muted ? 'Unmute' : 'Mute'}
        aria-pressed={player.muted}
        onClick={toggleMute}
        onKeyDown={(e) => {
          if (e.key === 'ArrowUp' || e.key === 'ArrowRight') setVolume(player.volume + 0.05)
          else if (e.key === 'ArrowDown' || e.key === 'ArrowLeft') setVolume(player.volume - 0.05)
          else return
          e.preventDefault()
        }}
        className={`${roundButton} bg-surface/50 ${player.muted ? 'text-accent' : 'text-muted'}`}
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
          <path d={icon} />
        </svg>
      </button>
      {/* Straight under it, upright. (Its top padding bridges the gap, so the pointer can move
          down onto it.) The slider is a level one turned upright: up is louder. */}
      <div
        className={`absolute left-1/2 top-full -translate-x-1/2 pt-2 transition-opacity duration-150 ${open ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
      >
        <div className="flex w-10 flex-col items-center gap-2 rounded-full bg-surface/80 pb-3 pt-4 shadow-lg backdrop-blur">
          <div className="relative h-32 w-5">
            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={level}
              aria-label="Volume"
              aria-orientation="vertical"
              tabIndex={open ? 0 : -1}
              onChange={(e) => setVolume(Number(e.target.value))}
              className="absolute left-1/2 top-1/2 w-32 -translate-x-1/2 -translate-y-1/2 -rotate-90"
              style={{ '--fill': `${level * 100}%` } as CSSProperties}
            />
          </div>
          <span className="text-[10px] text-muted tabular-nums">{Math.round(level * 100)}</span>
        </div>
      </div>
    </div>
  )
}

/**
 * The corner's controls, tucked into one button until it's clicked: then they move out of it,
 * to its left, one after the other (and back into it on the next click). The screen is the cover and the track until they're wanted.
 */
function Tucked({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const row = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  // Each is laid out where it ends up; how far that is from the button it comes out of, and
  // its turn (the nearest first), are worked out from where they are.
  useLayoutEffect(() => {
    const from = button.current?.offsetLeft
    if (from === undefined || !row.current) return
    const all = [...row.current.children] as HTMLElement[]
    all.forEach((el, i) => {
      el.style.setProperty('--tuck', `${from - el.offsetLeft}px`)
      el.style.transitionDelay = `${(all.length - 1 - i) * 35}ms`
    })
  })
  const label = open ? 'Hide the controls' : 'Show the controls'
  return (
    <>
      <div
        ref={row}
        inert={!open}
        aria-hidden={!open}
        className={`flex gap-1 [&>*]:transition-[transform,opacity] [&>*]:duration-300 [&>*]:ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:[&>*]:transition-none ${
          open ? '' : '[&>*]:translate-x-[var(--tuck,0px)] [&>*]:scale-50 [&>*]:opacity-0'
        }`}
      >
        {children}
      </div>
      <Tooltip content={label}>
        <button
          ref={button}
          type="button"
          aria-label={label}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className={`${roundButton} relative ${open ? 'bg-surface/80 text-text' : 'bg-surface/50 text-muted'}`}
        >
          {/* (An arrow the way they'll go: left, out of it; right, back into it.) */}
          <svg
            viewBox="0 0 24 24"
            className={`size-[18px] transition-transform duration-300 ${open ? 'rotate-180' : ''}`}
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="m15 6-6 6 6 6" />
          </svg>
        </button>
      </Tooltip>
    </>
  )
}

function RoundButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <Tooltip content={label}>
      <button type="button" aria-label={label} onClick={onClick} className={`${roundButton} bg-surface/50 text-muted`}>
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
          {children}
        </svg>
      </button>
    </Tooltip>
  )
}

// --- the cover, and its back: the track list ------------------------------------------------

function Cover({
  libraryId,
  item,
  art,
  player,
  mode,
}: {
  libraryId: number
  item: QueueItem
  art: string | null
  player: PlayerState
  mode: 'flip' | 'fade'
}) {
  const [flipped, onFlip] = useState(false)
  const flip = mode === 'flip'
  const back = sleeve(item.colour, item.album_item_key ?? item.item_key)
  const face = 'pop-cover absolute inset-0 overflow-hidden rounded-xl shadow-[0_30px_80px_rgba(0,0,0,.45)] [backface-visibility:hidden]'
  return (
    <div
      className={`relative size-full transition-transform duration-700 [transform-style:preserve-3d] ${flip && flipped ? '[transform:rotateY(180deg)]' : ''}`}
      style={{ transitionTimingFunction: 'cubic-bezier(.2,.8,.2,1)' }}
    >
      <button
        type="button"
        aria-label="Show the track list"
        onClick={() => onFlip(true)}
        className={`${face} transition-opacity duration-500 ${!flip && flipped ? 'pointer-events-none opacity-0' : ''}`}
      >
        {art ? <img src={art} alt="" className="size-full object-cover" /> : <span className="block size-full bg-surface-2" />}
      </button>
      <div
        className={`${face} ${back ? 'text-white' : 'bg-surface/85 backdrop-blur-xl'} transition-opacity duration-500 ${flip ? 'pop-back [transform:rotateY(180deg)]' : flipped ? '' : 'pointer-events-none opacity-0'}`}
        style={back ? { background: back } : undefined}
        onClick={(e) => {
          if (!(e.target as HTMLElement).closest('[data-song]')) onFlip(false)
        }}
      >
        {flipped && <TrackList libraryId={libraryId} item={item} player={player} sleeve={Boolean(back)} />}
      </div>
    </div>
  )
}

/** The back of the sleeve (as on the stage and in the crate): the cover's colour, darkened so
 * white reads on it, with one of four patterns (the same one for the same album). */
function sleeve(colour: string | null | undefined, seed: number): string | null {
  if (!colour) return null
  const ink = 'rgba(255,255,255,.08)'
  const pattern = [
    `repeating-linear-gradient(45deg, ${ink} 0 2px, transparent 2px 16px)`,
    `radial-gradient(${ink} 2.4px, transparent 2.8px) 0 0 / 18px 18px`,
    `repeating-radial-gradient(circle at 80% 82%, transparent 0 24px, ${ink} 24px 26px)`,
    `repeating-linear-gradient(0deg, ${ink} 0 2px, transparent 2px 16px)`,
  ][Math.abs(seed) % 4]
  return `${pattern}, color-mix(in srgb, ${colour} 72%, black)`
}

/** The note on a station's album back, once someone said not to show it again (this browser). */
const ALBUM_BACK_TOLD = 'humpback-album-back-told'

/** The album's songs (when an album plays), or what the queue has; on a station that keeps
 * what's next to itself (its rules), the back of the album the track is from, saying so. */
function TrackList({
  libraryId,
  item,
  player,
  sleeve = false,
}: {
  libraryId: number
  item: QueueItem
  player: PlayerState
  sleeve?: boolean
}) {
  const muted = sleeve ? 'text-white/60' : 'text-muted'
  // (As the queue does: a station that hides what's next hides it here too.)
  const secret = (player.station?.rules.queue ?? 'shown') !== 'shown'
  const fromAlbum = secret || (player.items.length > 0 && player.items.every((x) => x.album_item_key === item.album_item_key))
  // Why it's the album's back, in a popup until it's closed; or never again, once asked.
  const [told, setTold] = useState(() => secret && !localStorage.getItem(ALBUM_BACK_TOLD))
  const album = useAlbum(libraryId, fromAlbum && item.album_item_key ? item.album_item_key : 0)
  const rows: { key: number; title: string; sub: string | null; ms: number | null; itemId: number | null }[] =
    fromAlbum && album.data
      ? album.data.tracks.map((t) => ({
          key: t.item_key,
          title: t.title,
          sub: t.original_title,
          ms: t.duration_ms,
          itemId: player.items.find((x) => x.item_key === t.item_key)?.item_id ?? null,
        }))
      : player.items.map((x) => ({ key: x.item_key, title: x.title, sub: x.artist, ms: x.duration_ms, itemId: x.item_id }))
  // The one playing: by its place in the queue (a track can be in it twice), else (the album's
  // list) by the track. The ones before it are dimmed, as in the queue (not on a real radio's
  // album back: the album isn't played through, so nothing on it is "played").
  const nowAt = Math.max(
    0,
    fromAlbum && album.data ? rows.findIndex((r) => r.key === item.item_key) : rows.findIndex((r) => r.itemId === item.item_id),
  )
  const dimmed = !(fromAlbum && (secret || radioLike(player)))
  const list = useRef<HTMLOListElement>(null)
  // It opens (and stays, as the tracks go by) with the one playing at the top.
  useLayoutEffect(() => {
    scrollRowToTop(list.current?.querySelector<HTMLElement>('[data-now]') ?? null)
  }, [item.item_id, rows.length])
  // A right click (or a hold): the track's menu (one in the queue: Play next moves it up, or
  // it's taken out; not on a station's secret album back).
  const menuOf = (row: (typeof rows)[number]): MenuTarget => {
    const q = row.itemId !== null ? player.items.find((x) => x.item_id === row.itemId) : undefined
    return {
      kind: 'song',
      libraryId,
      key: row.key,
      title: row.title,
      artist: q?.artist ?? item.artist,
      album: q?.album ?? item.album,
      albumKey: q?.album_item_key ?? item.album_item_key,
      artistKey: q?.artist_item_key ?? item.artist_item_key,
      thumb: q?.thumb ?? item.thumb,
      queueItem: !secret && row.itemId !== null ? row.itemId : undefined,
    }
  }
  const playable = !secret && (!player.station || player.station.rules.skip)
  const play = (row: (typeof rows)[number]) => {
    if (row.itemId !== null) return jumpTo(row.itemId)
    void start(libraryId, { kind: 'songs', item_keys: rows.map((r) => r.key), start_item_key: row.key }, item.album)
  }
  return (
    <div className="relative flex h-full flex-col p-5 text-left">
      {told && (
        <div
          role="dialog"
          aria-label="The back of the album"
          className="absolute inset-x-5 top-3 z-10 rounded-xl bg-black/85 p-4 text-sm text-white shadow-xl backdrop-blur [animation:fade-in_.3s_ease-out]"
        >
          <p>The back of the album this track is from: what&rsquo;s next on {player.station?.name ?? 'this radio'} stays a surprise.</p>
          <div className="mt-3 flex justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                localStorage.setItem(ALBUM_BACK_TOLD, '1')
                setTold(false)
              }}
              className="rounded-full px-3 py-1.5 text-xs text-white/75 hover:bg-white/10 hover:text-white"
            >
              Don&rsquo;t show this again
            </button>
            <button
              type="button"
              onClick={() => setTold(false)}
              className="rounded-full bg-white/90 px-3 py-1.5 text-xs font-semibold text-[#111] hover:bg-white"
            >
              OK
            </button>
          </div>
        </div>
      )}
      <div className={`mb-3 min-w-0 pb-3 ${sleeve ? '' : 'border-b border-border'}`}>
        {/* (Big to small: the artist, then the album.) */}
        <span className={`block truncate text-xs font-semibold uppercase tracking-wider ${muted}`}>
          {fromAlbum ? item.artist : `${player.total} tracks`}
        </span>
        <b className="block truncate font-display text-lg">{fromAlbum ? item.album : (player.label ?? 'The queue')}</b>
      </div>
      <ol ref={list} className={`min-h-0 flex-1 overflow-y-auto ${sleeve ? '-mx-1 rounded-md bg-black/25 p-1' : ''}`}>
        {rows.map((row, i) => {
          const now = i === nowAt
          const dj = row.itemId !== null && player.dj.includes(row.itemId)
          const moar = row.itemId !== null && player.moar.includes(row.itemId)
          const pill = `shrink-0 self-center rounded border px-1 text-[10px] ${sleeve ? 'border-white/30 text-white/70' : 'border-border text-muted'}`
          return (
            <li
              key={`${row.key}-${i}`}
              data-now={now ? '' : undefined}
              className={dimmed && i < nowAt ? 'opacity-55' : undefined}
              {...menuProps(menuOf(row))}
            >
              <button
                type="button"
                data-song
                // (A station's own album back, or a real radio, where nothing's skipped to: to
                // read, not to play from, so its rules hold; no play pointer either.)
                disabled={!playable}
                onClick={() => play(row)}
                data-click={playable ? 'play' : undefined}
                className={`flex w-full items-baseline gap-3 rounded-lg px-2 py-1.5 text-left text-sm disabled:cursor-default ${
                  sleeve ? `hover:bg-white/12 ${now ? 'bg-white/17 font-semibold' : ''}` : `hover:bg-surface-2 ${now ? 'text-accent' : ''}`
                }`}
              >
                <span className={`w-5 shrink-0 text-right text-xs tabular-nums ${muted}`}>{now ? '♪' : i + 1}</span>
                <span className="min-w-0 flex-1 truncate">
                  {row.sub && !fromAlbum && <span className={muted}>{row.sub} · </span>}
                  {row.title}
                </span>
                {dj && (
                  <Tooltip content="Put in by the DJ, to lead the way">
                    <span className={pill}>DJ</span>
                  </Tooltip>
                )}
                {moar && <span className={pill}>MOAR!</span>}
                <span className={`text-xs tabular-nums ${muted}`}>{clock((row.ms ?? 0) / 1000)}</span>
              </button>
            </li>
          )
        })}
      </ol>
      {fromAlbum && album.data && (
        // As on a sleeve's back (Stage and crate): the record label and the year, and a barcode.
        <div className={`mt-3 flex items-end justify-between gap-4 pt-3 ${sleeve ? '' : 'border-t border-border'}`}>
          <span className={`min-w-0 truncate text-[11px] tracking-wide ${muted}`}>
            {backLine(album.data.item_key, album.data.studio, album.data.year)}
          </span>
          <Barcode seed={album.data.item_key} />
        </div>
      )}
    </div>
  )
}

/** A barcode (drawn: the album's own isn't known), the same for an album each time. */
function Barcode({ seed }: { seed: number }) {
  const bars = useMemo(() => {
    const r = seeded(seed * 2711 + 99)
    const out: { x: number; w: number }[] = []
    for (let x = 2; x < 72; x += 2) if (r() > 0.4) out.push({ x, w: r() > 0.7 ? 2 : 1 })
    return out
  }, [seed])
  return (
    <svg viewBox="0 0 76 40" className="h-8 w-[61px] shrink-0 rounded-[2px]" aria-hidden>
      <rect width="76" height="40" fill="#f4f1ea" />
      {bars.map((b) => (
        <rect key={b.x} x={b.x} y={3} width={b.w} height={32} fill="#111" />
      ))}
    </svg>
  )
}

// --- the song, and the controls -------------------------------------------------------------

function Info({
  libraryId,
  item,
  player,
  panel,
}: {
  libraryId: number
  item: QueueItem
  player: PlayerState
  panel: NowPlayingPanel | null
}) {
  const navigate = useNavigate()
  const settings = usePlayerSettings()
  const other = useControlled()
  const busy = player.status === 'playing' || player.status === 'loading'
  const go = (to: string) => {
    closeNowPlaying()
    navigate(to)
  }
  return (
    <div className="space-y-6">
      <div className="min-w-0">
        <PlayingFrom player={player} className="mb-2" />
        <h2
          className="font-display text-4xl font-bold leading-tight tracking-tight lg:text-5xl"
          {...menuProps({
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
          })}
        >
          {item.title}
        </h2>
        <p className="mt-2 truncate text-lg text-muted">
          {item.artist_item_key ? (
            <button
              type="button"
              onClick={() => go(`/library/artists/${item.artist_item_key}`)}
              data-click="open"
              className="hover:text-text hover:underline"
              {...menuProps({ kind: 'artist', libraryId, key: item.artist_item_key, title: item.artist ?? 'Artist' })}
            >
              {item.artist}
            </button>
          ) : (
            item.artist
          )}
          {item.album && (
            <>
              {' · '}
              {item.album_item_key ? (
                <button
                  type="button"
                  onClick={() => go(`/library/albums/${item.album_item_key}`)}
                  data-click="open"
                  className="hover:text-text hover:underline"
                  {...menuProps({
                    kind: 'album',
                    libraryId,
                    key: item.album_item_key,
                    title: item.album,
                    artist: item.artist,
                    artistKey: item.artist_item_key,
                    thumb: item.thumb,
                  })}
                >
                  {item.album}
                </button>
              ) : (
                item.album
              )}
              {item.year != null && ` (${item.year})`}
            </>
          )}
        </p>
        <div className="mt-3 flex min-w-0 items-center gap-2">
          <RateStars
            libraryId={libraryId}
            itemKey={item.item_key}
            value={item.user_rating}
            label={`Rate ${item.title}`}
            onRated={(r) => setItemRating(item.item_key, r)}
          />
          <span className="flex-1" />
          <TrackPills libraryId={libraryId} item={item} panel={panel} />
        </div>
        {item.cover_of?.artist && (
          <div className="mt-2 flex min-w-0">
            <CoverNote cover={item.cover_of} go={go} />
          </div>
        )}
      </div>

      {other && (
        <p className="flex items-center gap-1.5 text-sm font-semibold text-accent">
          <PlayerIcon kind={other.kind} className="size-4" />
          Playing on {nameOf(other)}
        </p>
      )}
      <Progress player={player} />

      <div className="flex items-center gap-2">
        <Control
          label="Shuffle"
          on={player.shuffled}
          onClick={() => void toggleShuffle()}
          d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"
          off={player.radio ? 'No shuffling on a radio: it chooses as it goes' : undefined}
        />
        <Control
          label="Previous"
          onClick={previous}
          d="M19 20 9 12l10-8v16ZM5 19V5"
          off={player.station && !player.station.rules.back ? 'No going back on this radio' : undefined}
        />
        <Tooltip content={busy ? 'Pause' : 'Play'}>
          <button
            type="button"
            aria-label={busy ? 'Pause' : 'Play'}
            onClick={toggle}
            className="pop-btn mx-1 flex size-16 items-center justify-center rounded-full bg-accent text-on-accent shadow-lg hover:bg-accent-strong transition-transform hover:scale-105"
          >
            {busy ? (
              <svg viewBox="0 0 24 24" className="size-7" aria-hidden>
                <rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
                <rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
              </svg>
            ) : (
              <svg viewBox="0 0 24 24" className="ml-1 size-7" aria-hidden>
                <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
              </svg>
            )}
          </button>
        </Tooltip>
        <Control
          label="Next"
          tip={nextTip(settings)}
          onClick={() => next('click')}
          onHold={() => next('hold')}
          d="m5 4 10 8-10 8V4ZM19 5v14"
          off={player.station && !player.station.rules.skip ? 'No skipping on this radio' : undefined}
        />
        {/* (Repeat, the DJ and MOAR! are this player's own: not while controlling another.) */}
        {!other && (
          <>
            <Control
              label="Repeat"
              on={player.repeat !== 'off'}
              onClick={cycleRepeat}
              d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3"
              badge={player.repeat === 'one' ? '1' : undefined}
              off={radioLike(player) ? 'No repeating on this radio: it plays on like a real one' : undefined}
            />
            <span className="ml-auto flex items-center gap-1 pl-2">
              <DjButton big />
              <MoarButton big className="ml-2" />
            </span>
          </>
        )}
      </div>
    </div>
  )
}

/** "Playing from OK Computer": the album, the playlist, or the radio it came from. */
export function PlayingFrom({ player, className = '' }: { player: PlayerState; className?: string }) {
  if (!player.label) return null
  return <p className={`${className} text-xs font-semibold uppercase tracking-wider text-muted`}>Playing from {player.label}</p>
}

/** Beside the stars: its lyrics (a click shows them), whose library it's from, and its format. */
export function TrackPills({ libraryId, item, panel }: { libraryId: number; item: QueueItem; panel: NowPlayingPanel | null }) {
  const lyricKind = useLyrics(libraryId, item.item_key).data?.kind
  return (
    <>
      {(lyricKind === 'word' || lyricKind === 'synced') && (
        <Tooltip content={lyricKind === 'word' ? 'Lyrics, word by word' : 'Lyrics, line by line'}>
          <button
            type="button"
            onClick={() => setPanel(panel === 'lyrics' ? null : 'lyrics')}
            data-grade={lyricKind === 'word' ? 'best' : 'good'}
            className={`rounded border-[1.5px] px-1.5 py-px text-[11px] font-semibold leading-[17px] tracking-wide text-muted hover:text-text ${GRADE_PILL[lyricKind === 'word' ? 'best' : 'good']}`}
          >
            {lyricKind === 'word' ? 'WORD LYRICS' : 'LYRICS'}
          </button>
        </Tooltip>
      )}
      <FriendBadge item={item} big />
      {formatLabel(item) && <FormatBadge item={item} big />}
    </>
  )
}

/** The track info at a scale (it grows and shrinks with the cover): drawn at its own size and
 * scaled, in a box as big as it looks, so the row lays out around what's seen. (A transform,
 * not zoom: its menus and the progress line measure where things are on screen.) */
export function InfoScaled({ scale, box, children }: { scale: number; box: RefObject<HTMLDivElement | null>; children: ReactNode }) {
  const inner = useRef<HTMLDivElement>(null)
  // The box's size is set here and not through state: as the view opens, the cover's flight in
  // measures where the cover will be in this same moment, and the row must be laid out by then
  // (through state, the box was a render late and the cover landed beside the track, then moved).
  useLayoutEffect(() => {
    const el = inner.current
    const outer = box.current
    if (!el || !outer) return
    const fit = () => {
      outer.style.width = `${el.offsetWidth * scale}px`
      outer.style.height = `${el.offsetHeight * scale}px`
    }
    fit()
    if (typeof ResizeObserver !== 'function') return
    const watch = new ResizeObserver(fit)
    watch.observe(el)
    return () => watch.disconnect()
  }, [scale, box])
  return (
    <div ref={box} className="relative flex-none transition-[width,height] duration-500 motion-reduce:transition-none">
      {/* (As wide as the row of controls: the title, the pills and the progress line wrap to it.) */}
      <div
        ref={inner}
        className="w-min min-w-[20rem] max-w-xl origin-top-left transition-transform duration-500 motion-reduce:transition-none"
        style={{ transform: `scale(${scale})` }}
      >
        {children}
      </div>
    </div>
  )
}

/** A cover (as Cover songs found it): whose song it is, linking to the original in the library
 * when it's there (its album, else its artist), else to the original on its source. Linking in
 * the library, a small info icon beside it still goes to the source (SecondHandSongs asks to be
 * linked to). */
export function CoverNote({ cover, go }: { cover: NonNullable<QueueItem['cover_of']>; go: (to: string) => void }) {
  const source = cover.source === 'musicbrainz' ? 'MusicBrainz' : 'SecondHandSongs'
  const body = (
    <>
      <svg
        viewBox="0 0 24 24"
        className="size-3 shrink-0"
        fill="none"
        stroke="currentColor"
        strokeWidth={2.2}
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
      >
        <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3" />
      </svg>
      <span className="truncate">
        {cover.artist ? (
          <>
            A cover · the original by <b className="font-semibold">{cover.artist}</b>
          </>
        ) : cover.title ? (
          <>
            A cover of <b className="font-semibold">{cover.title}</b>
          </>
        ) : (
          'A cover'
        )}
      </span>
    </>
  )
  // (As the format's pill beside it: no louder.)
  const pill =
    'inline-flex min-w-0 items-center gap-1 rounded border border-border px-1.5 py-px text-[11px] font-medium leading-[18px] tracking-wide text-muted'
  const mine = cover.original_album_item_key
    ? { to: `/library/albums/${cover.original_album_item_key}`, tip: 'The original, in your library' }
    : cover.artist_item_key
      ? { to: `/library/artists/${cover.artist_item_key}`, tip: `${cover.artist}, in your library` }
      : null
  if (mine)
    return (
      <span className="inline-flex min-w-0 items-center gap-1">
        <Tooltip content={mine.tip} className="min-w-0">
          <button type="button" onClick={() => go(mine.to)} className={`${pill} max-w-full hover:border-muted hover:text-text`}>
            {body}
          </button>
        </Tooltip>
        {cover.url && (
          <Tooltip content={`The original on ${source}`}>
            <a
              href={cover.url}
              target="_blank"
              rel="noreferrer"
              aria-label={`The original on ${source}`}
              data-no-out
              className="flex shrink-0 rounded p-0.5 text-muted hover:text-text"
            >
              <svg
                viewBox="0 0 24 24"
                className="size-3.5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
                <circle cx="12" cy="12" r="9" />
                <path d="M12 11v5M12 8h.01" />
              </svg>
            </a>
          </Tooltip>
        )}
      </span>
    )
  if (!cover.url) return <div className={pill}>{body}</div>
  return (
    <Tooltip content={`The original on ${source}`}>
      <a href={cover.url} target="_blank" rel="noreferrer" className={`${pill} hover:border-muted hover:text-text`}>
        {body}
      </a>
    </Tooltip>
  )
}

function Control({
  label,
  tip,
  onClick,
  onHold,
  d,
  on,
  badge,
  off,
}: {
  label: string
  tip?: string
  onClick: () => void
  onHold?: () => void
  d: string
  on?: boolean
  badge?: string
  off?: string
}) {
  const press = useLongPress(() => !off && onClick(), onHold && (() => !off && onHold()))
  return (
    <Tooltip content={off ?? tip ?? label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={on}
        aria-disabled={off ? true : undefined}
        {...press}
        className={`relative flex size-11 items-center justify-center rounded-full ${off ? 'cursor-not-allowed text-muted opacity-40' : `hover:bg-surface/60 ${on ? 'text-accent' : 'text-muted hover:text-text'}`}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-5"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d={d} />
        </svg>
        {badge && <span className="absolute text-[9px] font-bold">{badge}</span>}
      </button>
    </Tooltip>
  )
}

function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** The song's progress: press or drag anywhere on it; arrow keys. Drawn as the song's curve
 * (its loudness along it, mirrored) when it's been measured, else a line. */
export function Progress({ player }: { player: PlayerState }) {
  // A station that can't be skipped can't be jumped ahead in either: the curve only shows.
  const locked = Boolean(player.station && !player.station.rules.skip)
  const line = useRef<HTMLDivElement>(null)
  const clip = useId()
  const [drag, setDrag] = useState<number | null>(null)
  const length = player.duration
  const shown = drag ?? player.position
  const item = player.items[player.index]
  const levels = useLevels(player.libraryId, item?.item_key)
  // Where the pointer is along it (a line there).
  const [hover, setHover] = useState<number | null>(null)
  const curve = useMemo(() => outline(heights(levels.data ?? []), 1000), [levels.data])
  // (Beta, when it's turned on and the track's been analysed: the sound curve's bars.)
  const sound = useSoundCurves(player.libraryId, item?.item_key)
  const bars = useMemo(() => soundBars(levels.data ?? [], sound), [levels.data, sound])
  const stops = useMemo(() => lineStops(sound), [sound])
  const done = length ? Math.min(1, shown / length) : 0
  const at = (x: number) => {
    const r = line.current!.getBoundingClientRect()
    return Math.max(0, Math.min(1, (x - r.left) / r.width)) * length
  }
  return (
    <div>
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
        className={`group relative flex touch-none items-center ${locked ? 'cursor-default' : 'cursor-pointer'} ${curve ? 'h-10' : 'h-5'}`}
        onPointerDown={(e) => {
          if (!length || locked) return
          e.currentTarget.setPointerCapture(e.pointerId)
          setDrag(at(e.clientX))
          seek(at(e.clientX))
        }}
        onPointerMove={(e) => {
          if (length) setHover(at(e.clientX) / length)
          if (drag === null) return
          setDrag(at(e.clientX))
          seek(at(e.clientX))
        }}
        onPointerLeave={() => setHover(null)}
        onPointerUp={() => setDrag(null)}
        onPointerCancel={() => setDrag(null)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowRight') seek(player.position + 5)
          if (e.key === 'ArrowLeft') seek(player.position - 5)
        }}
      >
        {hover !== null && length > 0 && (
          // Where a click would go: a line, with the time there (a station that can't be skipped:
          // where it's playing, as it can't be moved).
          <span
            data-testid="hover-mark"
            className="pointer-events-none absolute inset-y-0 z-[1] w-0.5 -translate-x-1/2 rounded-full bg-text/80"
            style={{ left: `${(locked ? Math.min(1, player.position / length) : hover) * 100}%` }}
          >
            <span className="absolute -top-5 left-1/2 -translate-x-1/2 rounded bg-surface px-1 text-[11px] text-text tabular-nums shadow">
              {clock(locked ? player.position : hover * length)}
            </span>
          </span>
        )}
        {curve ? (
          <svg
            key={item?.item_id}
            viewBox="0 0 1000 2"
            preserveAspectRatio="none"
            className="h-full w-full origin-center animate-[np-curve_.5s_cubic-bezier(.2,.8,.2,1)] overflow-visible"
            aria-hidden
          >
            <defs>
              <clipPath id={clip}>
                <rect width={done * 1000} height={2} />
              </clipPath>
            </defs>
            {bars.length > 0 ? (
              <SoundBars bars={bars} done={done} mirrored curve={curve} stops={stops} />
            ) : (
              <>
                <path d={curve} className="fill-text/20 transition-[fill] group-hover:fill-text/30" />
                <path d={curve} clipPath={`url(#${clip})`} className="fill-accent" />
                {/* (Its edge, where a style draws one: as thick however the curve is stretched.) */}
                <path d={curve} className="pop-shape" fill="none" stroke="none" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
              </>
            )}
          </svg>
        ) : (
          <div className="pop-track relative h-1 w-full rounded-full bg-text/15 transition-[height] group-hover:h-1.5">
            <div className="h-full rounded-full bg-accent" style={{ width: `${done * 100}%` }} />
            <div
              className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent opacity-0 shadow transition-opacity group-hover:opacity-100"
              style={{ left: `${done * 100}%` }}
            />
          </div>
        )}
        {curve && <CurveLine />}
      </div>
      <div className="mt-1 flex justify-between text-xs text-muted tabular-nums">
        <span>{clock(shown)}</span>
        <span>-{clock(Math.max(0, length - shown))}</span>
      </div>
    </div>
  )
}

// --- About, Lyrics and the queue ---------------------------------------------------------------

const TABS: { value: NowPlayingPanel; label: string }[] = [
  { value: 'about', label: 'About' },
  { value: 'lyrics', label: 'Lyrics' },
  { value: 'queue', label: 'Queue' },
]
const WITH_BROADCAST: typeof TABS = [...TABS, { value: 'broadcast', label: 'Broadcast' }]

function Panel({
  libraryId,
  item,
  player,
  tab,
  open,
  onBroadcast,
  saving,
}: {
  libraryId: number
  item: QueueItem
  player: PlayerState
  tab: NowPlayingPanel
  open: boolean
  /** Start a broadcast (null: they're not allowed, and there's no tab). */
  onBroadcast: (() => void) | null
  /** Whether the queue has Save this session. */
  saving: boolean
}) {
  const pw = useWidth('np')
  return (
    <aside
      className={`side-panel absolute inset-y-0 right-0 z-10 flex flex-col border-l border-border/60 bg-surface/75 backdrop-blur-xl transition-transform duration-500 ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none ${open ? '' : 'translate-x-full'}`}
      style={{ width: pw }}
      aria-label="About, lyrics, and the queue"
      aria-hidden={!open}
      inert={!open}
    >
      {open && <Sizer which="np" label="The panel’s width" />}
      <FlagArea>
        <PanelTabs tabs={onBroadcast ? WITH_BROADCAST : TABS} value={tab} onChange={setPanel} className="p-3 pr-12" />
        <div className={`relative min-h-0 flex-1 overflow-y-auto pb-6 ${tab === 'queue' ? 'px-2' : 'px-5'}`}>
          {tab === 'about' ? (
            <About libraryId={libraryId} item={item} />
          ) : tab === 'lyrics' ? (
            <LyricsView libraryId={libraryId} item={item} player={player} />
          ) : tab === 'broadcast' && onBroadcast ? (
            <BroadcastPanel libraryId={libraryId} onStart={onBroadcast} />
          ) : (
            // (The tab names it: no heading, and no pinning beside the page from here.)
            <QueueList player={player} pinned heading={false} saving={saving} />
          )}
        </div>
      </FlagArea>
    </aside>
  )
}
