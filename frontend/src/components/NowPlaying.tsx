import { useQuery } from '@tanstack/react-query'
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { usePlayerSettings, useSetPreferences } from '../api/hooks'
import { imageUrl, useAlbum, useArtist } from '../api/library'
import { fetchLyrics, useLevels, type Lyrics, type QueueItem } from '../api/player'
import { countryFlag, countryName } from '../places'
import {
  current,
  cycleRepeat,
  jumpTo,
  next,
  previous,
  seek,
  setVolume,
  start,
  toggle,
  toggleMute,
  toggleShuffle,
  usePlayer,
  type PlayerState,
} from '../player/engine'
import { formatLabel } from '../player/format'
import { startCasting, stopCasting, useCast } from '../player/cast'
import { openKaraoke, type KaraokeMode } from '../player/karaoke'
import { heights, outline } from '../player/levels'
import { closeNowPlaying, setPanel, useNowPlayingView } from '../player/nowPlaying'
import { backLine, seeded } from '../albumArt'
import { DjButton } from './StationTuner'
import { MoarButton } from './Moar'
import { FormatBadge } from './NowPlayingBar'
import { Tooltip } from './Tooltip'

/**
 * Now playing, full screen (as in the Play mockup). It slides up from the bottom as the bar's
 * cover grows into the big one (and back down, the cover shrinking back into the bar). The big
 * cover on a blurred copy of itself; a click turns it over (or fades, a setting) to the track
 * list: the album's songs, or a radio's or playlist's queue; a click on a song plays it, off
 * one turns it back. The cover on the left or the right; the browser's full screen. About and
 * Lyrics in a panel from the right edge: lyrics follow the song by the line (or the word), and a
 * click on a line goes there.
 */

const MS = 560

export function NowPlaying() {
  const view = useNowPlayingView()
  const player = usePlayer()
  const item = current()
  const [shown, setShown] = useState(false) // (stays while it slides away)
  if (view.open && !shown) setShown(true)
  useEffect(() => {
    if (!item && view.open) closeNowPlaying()
  }, [item, view.open])
  if (!shown || !item || player.serverId === null) return null
  return <View player={player} item={item} serverId={player.serverId} open={view.open} from={view.from} panel={view.panel} onGone={() => setShown(false)} />
}

function View({
  player,
  item,
  serverId,
  open,
  from,
  panel,
  onGone,
}: {
  player: PlayerState
  item: QueueItem
  serverId: number
  open: boolean
  from: DOMRect | null
  panel: 'about' | 'lyrics' | null
  onGone: () => void
}) {
  const root = useRef<HTMLDivElement>(null)
  const coverBox = useRef<HTMLDivElement>(null)
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  // (No movement for those who'd rather not, or where the browser can't animate.)
  const still =
    window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true || typeof HTMLElement.prototype.animate !== 'function'
  const art = imageUrl(serverId, item.thumb, 1200)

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
    if (!still && coverBox.current && infoBox.current) swapFrom.current = [coverBox.current.getBoundingClientRect(), infoBox.current.getBoundingClientRect()]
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

  // The panel slides out with what it showed (and shows nothing until it's first opened).
  const [shownTab, setShownTab] = useState(panel)
  if (panel && panel !== shownTab) setShownTab(panel)
  const fullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen()
    else void root.current?.requestFullscreen?.()
  }

  return (
    <div ref={root} role="dialog" aria-label="Now playing" aria-modal="true" className="np-full fixed inset-0 z-40 overflow-hidden text-text">
      <div className="absolute inset-0 -z-10 bg-bg" aria-hidden>
        {art && <img src={art} alt="" className="size-full scale-125 object-cover opacity-80 blur-[70px] saturate-125" />}
        <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_30%_40%,color-mix(in_srgb,var(--color-bg)_35%,transparent),color-mix(in_srgb,var(--color-bg)_78%,transparent))]" />
      </div>

      <div
        className={`absolute top-4 z-20 flex gap-1 transition-[right] duration-500 ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none ${panel ? 'right-[25rem]' : 'right-4'}`}
      >
        <KaraokeButton serverId={serverId} item={item} />
        <CastButton />
        <VolumeButton player={player} />
        <RoundButton label={right ? 'The cover on the left' : 'The cover on the right'} onClick={swapSides}>
          <path d="M7 7h10M7 7l3-3M7 7l3 3M17 17H7M17 17l-3-3M17 17l-3 3" />
        </RoundButton>
        <RoundButton label="Full screen" onClick={fullscreen}>
          <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />
        </RoundButton>
        <RoundButton label="Close now playing" onClick={closeNowPlaying}>
          <path d="m6 9 6 6 6-6" />
        </RoundButton>
      </div>

      <div
        className={`mx-auto flex h-full max-w-6xl items-center gap-12 px-10 transition-[padding] duration-500 ${panel ? 'pr-[26rem]' : ''} ${right ? 'flex-row-reverse' : ''}`}
      >
        <div
          ref={coverBox}
          className={`relative aspect-square shrink-0 transition-[width] duration-500 [perspective:1600px] ${panel ? 'w-[min(50vh,28vw)]' : 'w-[min(62vh,44vw)]'}`}
        >
          {/* (Another album: the cover's the right way up again.) */}
          <Cover key={item.album_rating_key ?? item.rating_key} serverId={serverId} item={item} art={art} player={player} mode={settings.track_list} />
        </div>
        {/* (As wide as the row of controls: the title, the pills and the progress line wrap to it.) */}
        <div ref={infoBox} className="relative w-min min-w-[20rem] max-w-xl flex-none">
          <Info serverId={serverId} item={item} player={player} panel={panel} />
        </div>
      </div>

      <Tooltip
        content={panel ? 'Close the panel' : 'About and lyrics'}
        className={`absolute top-1/2 z-20 -translate-y-1/2 transition-[right] duration-500 ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none ${panel ? 'right-[24rem]' : 'right-0'}`}
      >
        <button
          type="button"
          aria-label={panel ? 'Close the panel' : 'About and lyrics'}
          onClick={() => setPanel(panel ? null : 'about')}
          className="flex h-16 w-7 items-center justify-center rounded-l-xl bg-surface/60 text-muted backdrop-blur hover:text-text"
        >
          <svg viewBox="0 0 24 24" className={`size-4 transition-transform ${panel ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" aria-hidden>
            <path d="m15 6-6 6 6 6" />
          </svg>
        </button>
      </Tooltip>
      {shownTab && <Panel serverId={serverId} item={item} player={player} tab={panel ?? shownTab} open={panel !== null} />}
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
function KaraokeButton({ serverId, item }: { serverId: number; item: QueueItem }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const kind = useLyrics(serverId, item.rating_key).data?.kind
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
        <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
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
        <div role="menu" aria-label="Karaoke and sing-along" className="absolute right-0 top-12 w-80 rounded-[14px] border border-border bg-surface/95 p-1.5 shadow-[0_20px_60px_rgba(0,0,0,.5)] backdrop-blur-md">
          {choice('karaoke', 'Karaoke', `Full screen, two lines at a time; ${kind === 'synced' ? 'each line fills as it’s sung (this song is timed by the line)' : 'each word fills as it’s sung'}. The covers pan behind.`, 'M12 2.5a3 3 0 0 1 3 3v5.5a3 3 0 0 1-6 0V5.5a3 3 0 0 1 3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4M8.5 21.5h7')}
          {choice('sing', 'Sing along', 'Full screen, the lyrics scrolling, the line being sung lighting up.', 'M4 6h10M4 11h14M4 16h8M18 14v6M18 20a2 2 0 1 1-2-2')}
          {!can && (
            <p className="mx-2.5 mb-1.5 mt-1 rounded-lg bg-white/5 px-2.5 py-2 text-xs text-muted">
              {kind === undefined ? 'Looking for its lyrics…' : `${item.title} has no timed lyrics (Plex has none, or only plain ones), so there’s nothing to sing along to.`}
            </p>
          )}
        </div>
      )}
    </div>
  )
}

/** Casting to a TV (in Chrome, with a Chromecast about): pick one, or stop. */
function CastButton() {
  const cast = useCast()
  if (!cast.available) return null
  return (
    <Tooltip content={cast.connected ? `Casting to ${cast.device ?? 'a TV'}: stop` : 'Play it on a TV (Chromecast)'}>
      <button
        type="button"
        aria-label={cast.connected ? `Stop casting to ${cast.device ?? 'the TV'}` : 'Cast'}
        aria-pressed={cast.connected}
        onClick={() => (cast.connected ? stopCasting() : void startCasting().catch(() => undefined))}
        className={`flex size-10 items-center justify-center rounded-full backdrop-blur ${cast.connected ? 'bg-accent/20 text-accent' : 'bg-surface/50 text-muted hover:bg-surface/80 hover:text-text'}`}
      >
        <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M2 16a5 5 0 0 1 5 5M2 12a9 9 0 0 1 9 9M2 8.5V6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6M2 20h.01" />
        </svg>
      </button>
    </Tooltip>
  )
}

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
        className={`flex size-10 items-center justify-center rounded-full bg-surface/50 backdrop-blur hover:bg-surface/80 hover:text-text ${player.muted ? 'text-accent' : 'text-muted'}`}
      >
        <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d={icon} />
        </svg>
      </button>
      {/* Straight under it, upright. (Its top padding bridges the gap, so the pointer can move
          down onto it.) The slider is a level one turned upright: up is louder. */}
      <div className={`absolute left-1/2 top-full -translate-x-1/2 pt-2 transition-opacity duration-150 ${open ? 'opacity-100' : 'pointer-events-none opacity-0'}`}>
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

function RoundButton({ label, onClick, children }: { label: string; onClick: () => void; children: ReactNode }) {
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        onClick={onClick}
        className="flex size-10 items-center justify-center rounded-full bg-surface/50 text-muted backdrop-blur hover:bg-surface/80 hover:text-text"
      >
        <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          {children}
        </svg>
      </button>
    </Tooltip>
  )
}

// --- the cover, and its back: the track list ------------------------------------------------

function Cover({
  serverId,
  item,
  art,
  player,
  mode,
}: {
  serverId: number
  item: QueueItem
  art: string | null
  player: PlayerState
  mode: 'flip' | 'fade'
}) {
  const [flipped, onFlip] = useState(false)
  const flip = mode === 'flip'
  const back = sleeve(item.colour, item.album_rating_key ?? item.rating_key)
  const face = 'absolute inset-0 overflow-hidden rounded-xl shadow-[0_30px_80px_rgba(0,0,0,.45)] [backface-visibility:hidden]'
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
        className={`${face} ${back ? 'text-white' : 'bg-surface/85 backdrop-blur-xl'} transition-opacity duration-500 ${flip ? '[transform:rotateY(180deg)]' : flipped ? '' : 'pointer-events-none opacity-0'}`}
        style={back ? { background: back } : undefined}
        onClick={(e) => {
          if (!(e.target as HTMLElement).closest('[data-song]')) onFlip(false)
        }}
      >
        {flipped && <TrackList serverId={serverId} item={item} player={player} sleeve={Boolean(back)} />}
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

/** The album's songs (when an album plays), or what the queue has. */
function TrackList({ serverId, item, player, sleeve = false }: { serverId: number; item: QueueItem; player: PlayerState; sleeve?: boolean }) {
  const muted = sleeve ? 'text-white/60' : 'text-muted'
  const fromAlbum = player.items.length > 0 && player.items.every((x) => x.album_rating_key === item.album_rating_key)
  const album = useAlbum(serverId, fromAlbum && item.album_rating_key ? item.album_rating_key : 0)
  const rows: { key: number; title: string; sub: string | null; ms: number | null; itemId: number | null }[] =
    fromAlbum && album.data
      ? album.data.tracks.map((t) => ({
          key: t.rating_key,
          title: t.title,
          sub: t.original_title,
          ms: t.duration_ms,
          itemId: player.items.find((x) => x.rating_key === t.rating_key)?.item_id ?? null,
        }))
      : player.items.map((x) => ({ key: x.rating_key, title: x.title, sub: x.artist, ms: x.duration_ms, itemId: x.item_id }))
  const play = (row: (typeof rows)[number]) => {
    if (row.itemId !== null) return jumpTo(row.itemId)
    void start(serverId, { kind: 'songs', rating_keys: rows.map((r) => r.key), start_rating_key: row.key }, item.album)
  }
  return (
    <div className="flex h-full flex-col p-5 text-left">
      <div className={`mb-3 min-w-0 pb-3 ${sleeve ? '' : 'border-b border-border'}`}>
        {/* (Big to small: the artist, then the album.) */}
        <span className={`block truncate text-xs font-semibold uppercase tracking-wider ${muted}`}>{fromAlbum ? item.artist : `${player.total} songs`}</span>
        <b className="block truncate font-display text-lg">{fromAlbum ? item.album : (player.label ?? 'The queue')}</b>
      </div>
      <ol className={`min-h-0 flex-1 overflow-y-auto ${sleeve ? '-mx-1 rounded-md bg-black/25 p-1' : ''}`}>
        {rows.map((row, i) => {
          const now = row.key === item.rating_key
          return (
            <li key={`${row.key}-${i}`}>
              <button
                type="button"
                data-song
                onClick={() => play(row)}
                className={`flex w-full items-baseline gap-3 rounded-lg px-2 py-1.5 text-left text-sm ${
                  sleeve ? `hover:bg-white/12 ${now ? 'bg-white/17 font-semibold' : ''}` : `hover:bg-surface-2 ${now ? 'text-accent' : ''}`
                }`}
              >
                <span className={`w-5 shrink-0 text-right text-xs tabular-nums ${muted}`}>{now ? '♪' : i + 1}</span>
                <span className="min-w-0 flex-1 truncate">
                  {row.sub && !fromAlbum && <span className={muted}>{row.sub} · </span>}
                  {row.title}
                </span>
                <span className={`text-xs tabular-nums ${muted}`}>{clock((row.ms ?? 0) / 1000)}</span>
              </button>
            </li>
          )
        })}
      </ol>
      {fromAlbum && album.data && (
        // As on a sleeve's back (Stage and crate): the record label and the year, and a barcode.
        <div className={`mt-3 flex items-end justify-between gap-4 pt-3 ${sleeve ? '' : 'border-t border-border'}`}>
          <span className={`min-w-0 truncate text-[11px] tracking-wide ${muted}`}>{backLine(album.data.rating_key, album.data.studio, album.data.year)}</span>
          <Barcode seed={album.data.rating_key} />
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

function Info({ serverId, item, player, panel }: { serverId: number; item: QueueItem; player: PlayerState; panel: 'about' | 'lyrics' | null }) {
  const navigate = useNavigate()
  const lyrics = useLyrics(serverId, item.rating_key)
  const busy = player.status === 'playing' || player.status === 'loading'
  const go = (to: string) => {
    closeNowPlaying()
    navigate(to)
  }
  const label = formatLabel(item)
  const lyricKind = lyrics.data?.kind
  return (
    <div className="space-y-6">
      <div className="min-w-0">
        {player.label && <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Playing from {player.label}</p>}
        <h2 className="font-display text-4xl font-bold leading-tight tracking-tight lg:text-5xl">{item.title}</h2>
        <p className="mt-2 truncate text-lg text-muted">
          {item.artist_rating_key ? (
            <button type="button" onClick={() => go(`/library/artists/${item.artist_rating_key}`)} className="hover:text-text hover:underline">
              {item.artist}
            </button>
          ) : (
            item.artist
          )}
          {item.album && (
            <>
              {' · '}
              {item.album_rating_key ? (
                <button type="button" onClick={() => go(`/library/albums/${item.album_rating_key}`)} className="hover:text-text hover:underline">
                  {item.album}
                </button>
              ) : (
                item.album
              )}
            </>
          )}
        </p>
        <div className="mt-3 flex min-w-0 items-center gap-2">
          {label && <FormatBadge item={item} big />}
          {item.cover_of?.artist && <CoverNote cover={item.cover_of} />}
          {(lyricKind === 'word' || lyricKind === 'synced') && (
            <Tooltip content={lyricKind === 'word' ? 'Lyrics, word by word' : 'Lyrics, line by line'}>
              <button
                type="button"
                onClick={() => setPanel(panel === 'lyrics' ? null : 'lyrics')}
                className="rounded border border-border px-1.5 py-px text-[11px] font-semibold leading-[18px] tracking-wide text-muted hover:text-text"
              >
                {lyricKind === 'word' ? 'WORD LYRICS' : 'LYRICS'}
              </button>
            </Tooltip>
          )}
        </div>
      </div>

      <Progress player={player} />

      <div className="flex items-center gap-2">
        <Control label="Shuffle" on={player.shuffled} onClick={() => void toggleShuffle()} d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
        <Control
          label="Previous"
          onClick={previous}
          d="M19 20 9 12l10-8v16ZM5 19V5"
          off={player.station && !player.station.rules.back ? 'No going back on this station' : undefined}
        />
        <Tooltip content={busy ? 'Pause' : 'Play'}>
          <button
            type="button"
            aria-label={busy ? 'Pause' : 'Play'}
            onClick={toggle}
            className="mx-1 flex size-16 items-center justify-center rounded-full bg-accent text-on-accent shadow-lg hover:bg-accent-strong transition-transform hover:scale-105"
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
          onClick={next}
          d="m5 4 10 8-10 8V4ZM19 5v14"
          off={player.station && !player.station.rules.skip ? 'No skipping on this station' : undefined}
        />
        <Control
          label="Repeat"
          on={player.repeat !== 'off'}
          onClick={cycleRepeat}
          d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3"
          badge={player.repeat === 'one' ? '1' : undefined}
        />
        <span className="ml-auto flex items-center gap-1 pl-2">
          <DjButton big />
          <MoarButton big />
        </span>
      </div>
    </div>
  )
}

/** A cover (as Cover songs found it): whose song it is, linking to the original on its source. */
function CoverNote({ cover }: { cover: NonNullable<QueueItem['cover_of']> }) {
  const source = cover.source === 'musicbrainz' ? 'MusicBrainz' : 'SecondHandSongs'
  const body = (
    <>
      <svg viewBox="0 0 24 24" className="size-3 shrink-0" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3" />
      </svg>
      <span className="truncate">
        A cover · the original by <b className="font-semibold">{cover.artist}</b>
      </span>
    </>
  )
  // (As the format's pill beside it: no louder.)
  const pill = 'inline-flex min-w-0 items-center gap-1 rounded border border-border px-1.5 py-px text-[11px] font-medium leading-[18px] tracking-wide text-muted'
  if (!cover.url) return <div className={pill}>{body}</div>
  return (
    <Tooltip content={`The original on ${source}`}>
      <a href={cover.url} target="_blank" rel="noreferrer" className={`${pill} hover:border-muted hover:text-text`}>
        {body}
      </a>
    </Tooltip>
  )
}

function Control({ label, onClick, d, on, badge, off }: { label: string; onClick: () => void; d: string; on?: boolean; badge?: string; off?: string }) {
  return (
    <Tooltip content={off ?? label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={on}
        aria-disabled={off ? true : undefined}
        onClick={() => !off && onClick()}
        className={`relative flex size-11 items-center justify-center rounded-full ${off ? 'cursor-not-allowed text-muted opacity-40' : `hover:bg-surface/60 ${on ? 'text-accent' : 'text-muted hover:text-text'}`}`}
      >
        <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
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
 * (its loudness along it, mirrored, as Plexamp does) when Plex has analysed it, else a line. */
function Progress({ player }: { player: PlayerState }) {
  const line = useRef<HTMLDivElement>(null)
  const clip = useId()
  const [drag, setDrag] = useState<number | null>(null)
  const length = player.duration
  const shown = drag ?? player.position
  const item = player.items[player.index]
  const levels = useLevels(player.serverId, item?.rating_key)
  // Where the pointer is along it (a line there).
  const [hover, setHover] = useState<number | null>(null)
  const curve = useMemo(() => outline(heights(levels.data ?? []), 1000), [levels.data])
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
        aria-label="Where in the song"
        aria-valuemin={0}
        aria-valuemax={Math.round(length)}
        aria-valuenow={Math.round(shown)}
        aria-valuetext={`${clock(shown)} of ${clock(length)}`}
        className={`group relative flex cursor-pointer touch-none items-center ${curve ? 'h-10' : 'h-5'}`}
        onPointerDown={(e) => {
          if (!length) return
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
        {hover !== null && (
          // Where a click would go: a line, with the time there.
          <span data-testid="hover-mark" className="pointer-events-none absolute inset-y-0 z-[1] w-0.5 -translate-x-1/2 rounded-full bg-text/80" style={{ left: `${hover * 100}%` }}>
            <span className="absolute -top-5 left-1/2 -translate-x-1/2 rounded bg-surface px-1 text-[11px] text-text tabular-nums shadow">{clock(hover * length)}</span>
          </span>
        )}
        {curve ? (
          <svg key={item?.item_id} viewBox="0 0 1000 2" preserveAspectRatio="none" className="h-full w-full origin-center animate-[np-curve_.5s_cubic-bezier(.2,.8,.2,1)]" aria-hidden>
            <defs>
              <clipPath id={clip}>
                <rect width={done * 1000} height={2} />
              </clipPath>
            </defs>
            <path d={curve} className="fill-text/20 transition-[fill] group-hover:fill-text/30" />
            <path d={curve} clipPath={`url(#${clip})`} className="fill-accent" />
          </svg>
        ) : (
          <div className="relative h-1 w-full rounded-full bg-text/15 transition-[height] group-hover:h-1.5">
            <div className="h-full rounded-full bg-accent" style={{ width: `${done * 100}%` }} />
            <div className="absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent opacity-0 shadow transition-opacity group-hover:opacity-100" style={{ left: `${done * 100}%` }} />
          </div>
        )}
      </div>
      <div className="mt-1 flex justify-between text-xs text-muted tabular-nums">
        <span>{clock(shown)}</span>
        <span>-{clock(Math.max(0, length - shown))}</span>
      </div>
    </div>
  )
}

// --- About and Lyrics ------------------------------------------------------------------------

function useLyrics(serverId: number, ratingKey: number) {
  return useQuery<Lyrics>({ queryKey: ['player', serverId, 'lyrics', ratingKey], queryFn: () => fetchLyrics(serverId, ratingKey), staleTime: 60 * 60_000 })
}

function Panel({ serverId, item, player, tab, open }: { serverId: number; item: QueueItem; player: PlayerState; tab: 'about' | 'lyrics'; open: boolean }) {
  return (
    <aside
      className={`absolute inset-y-0 right-0 z-10 flex w-[24rem] flex-col border-l border-border/60 bg-surface/75 backdrop-blur-xl transition-transform duration-500 ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none ${open ? '' : 'translate-x-full'}`}
      aria-label="About and lyrics"
      aria-hidden={!open}
      inert={!open}
    >
      <div role="tablist" className="flex gap-1 p-3 pr-12">
        {(['about', 'lyrics'] as const).map((t) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={tab === t}
            onClick={() => setPanel(t)}
            className={`rounded-full px-3.5 py-1.5 text-sm font-semibold ${tab === t ? 'bg-text text-bg' : 'text-muted hover:text-text'}`}
          >
            {t === 'about' ? 'About' : 'Lyrics'}
          </button>
        ))}
      </div>
      <div className="relative min-h-0 flex-1 overflow-y-auto px-5 pb-6">
        {tab === 'about' ? <About serverId={serverId} item={item} /> : <LyricsView serverId={serverId} item={item} player={player} />}
      </div>
    </aside>
  )
}

function About({ serverId, item }: { serverId: number; item: QueueItem }) {
  const artist = useArtist(serverId, item.artist_rating_key ?? 0)
  const album = useAlbum(serverId, item.album_rating_key ?? 0)
  const navigate = useNavigate()
  const a = item.artist_rating_key ? artist.data : undefined
  const al = item.album_rating_key ? album.data : undefined
  return (
    <div className="space-y-6 text-sm leading-relaxed">
      {a && (
        <section>
          <h3 className="mb-2 flex items-center gap-2 font-display text-xl font-bold">
            {a.title}
            {a.country && countryFlag(a.country) && (
              <span role="img" aria-label={`From ${countryName(a.country)}`}>
                {countryFlag(a.country)}
              </span>
            )}
          </h3>
          {a.summary ? <p className="whitespace-pre-line text-muted">{a.summary}</p> : <p className="text-muted">Nothing written about this artist yet.</p>}
          {a.similar.length > 0 && (
            <div className="mt-4">
              <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">Similar artists</h4>
              <div className="flex flex-wrap gap-1.5">
                {a.similar.slice(0, 10).map((s) =>
                  s.rating_key ? (
                    <button
                      key={s.name}
                      type="button"
                      onClick={() => {
                        closeNowPlaying()
                        navigate(`/library/artists/${s.rating_key}`)
                      }}
                      className="rounded-full bg-surface-2 px-2.5 py-1 text-xs hover:bg-border"
                    >
                      {s.name}
                    </button>
                  ) : (
                    <span key={s.name} className="rounded-full border border-border px-2.5 py-1 text-xs text-muted">
                      {s.name}
                    </span>
                  ),
                )}
              </div>
            </div>
          )}
        </section>
      )}
      {al?.summary && (
        <section>
          <h3 className="mb-2 font-display text-lg font-bold">{al.title}</h3>
          <p className="whitespace-pre-line text-muted">{al.summary}</p>
        </section>
      )}
      {!a && !al && <p className="text-muted">Nothing to tell about this one.</p>}
    </div>
  )
}

/** The lyrics, following the song: the line being sung lit (and kept in view), its words lit
 * as they're sung when the file has them; a click on a line goes there. */
function LyricsView({ serverId, item, player }: { serverId: number; item: QueueItem; player: PlayerState }) {
  const lyrics = useLyrics(serverId, item.rating_key)
  const box = useRef<HTMLOListElement>(null)
  const ms = player.position * 1000
  const lines = lyrics.data?.lines ?? []
  const timed = lyrics.data?.kind === 'word' || lyrics.data?.kind === 'synced'
  let now = -1
  if (timed) for (let i = 0; i < lines.length; i++) if ((lines[i].time_ms ?? 0) <= ms) now = i
  useEffect(() => {
    // The panel's list scrolls (not the page: scrollIntoView would shift the whole view).
    const el = box.current?.children[now] as HTMLElement | undefined
    const scroller = box.current?.parentElement
    if (now < 0 || !el || !scroller) return
    scroller.scrollTo?.({ top: el.offsetTop - scroller.clientHeight / 2 + el.offsetHeight / 2, behavior: 'smooth' })
  }, [now])
  if (lyrics.isPending) return <p className="text-muted">Looking for the lyrics…</p>
  if (!lines.length) return <p className="text-muted">No lyrics for this song in its files or in Plex.</p>
  return (
    <ol ref={box} className="space-y-3 py-[30vh] font-display text-xl font-bold leading-snug">
      {lines.map((line, i) => (
        <li key={i}>
          <button
            type="button"
            disabled={!timed}
            onClick={() => line.time_ms !== null && seek(line.time_ms / 1000)}
            className={`text-left transition-colors ${!timed ? 'cursor-default text-text' : i === now ? 'text-text' : i < now ? 'text-muted/70 hover:text-text' : 'text-muted hover:text-text'}`}
          >
            {line.words.length && i === now
              ? line.words.map((w, j) => (
                  <span key={j} className={w.time_ms <= ms ? 'text-accent' : ''}>
                    {w.text}{' '}
                  </span>
                ))
              : line.text || '♪'}
          </button>
        </li>
      ))}
    </ol>
  )
}
