import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useBlocker, useNavigate, useSearchParams } from 'react-router'
import { useAppLook } from '../appLook'
import { keys, usePlayerSettings } from '../api/hooks'
import { imageUrl } from '../api/library'
import type { QueueItem } from '../api/player'
import { About, LyricsView } from '../components/AboutLyrics'
import { Mark } from '../components/Mark'
import { MiniFrame } from '../components/MiniFrame'
import { Note } from '../components/Note'
import { CoverNote, NowPlayingScreen, PlayingFrom, Progress, TrackPills } from '../components/NowPlaying'
import { PlayerIcon } from '../components/PlayingOn'
import { QueueList } from '../components/QueuePanel'
import { MoreButton, QuickMenu } from '../components/QuickMenu'
import { RateStars } from '../components/RateStars'
import { Shortcuts } from '../components/Shortcuts'
import { DjButton } from '../components/StationTuner'
import { Tooltip } from '../components/Tooltip'
import { nextTip, useLongPress } from '../components/longPress'
import { cycleRepeat, dismissError, radioLike, setItemRating, type PlayerState } from '../player/engine'
import { followPlayer, keepBounds, openInPlayer, savedInMini } from '../player/mini'
import { useOnSaved } from '../player/miniHooks'
import { miniLayout, tallLayout, wideLayout, type MiniLayout } from '../player/miniLayout'
import { openNowPlaying, setPanel, useNowPlayingView, type NowPlayingPanel } from '../player/nowPlaying'
import { useWindowSize } from '../player/nowPlayingLayout'
import { nameOf, next, previous, toggle, toggleShuffle, useControlled, useShownPlayer } from '../player/playingOn'
import { menuProps, type MenuTarget } from '../player/quickMenu'

/**
 * The mini window (player/mini.ts): just Now playing, in a window of its own, laid out by its
 * size (player/miniLayout.ts). Small: the cover, with the buttons over it under the pointer. In
 * between: as on the iPhone, upright or on its side, where the lyrics, the queue, or About take
 * the cover's place. Large: the whole Now playing screen, with its sidebar. It plays nothing:
 * the window that opened it does, and opens the pages this one links to.
 */
export function MiniPage() {
  const [params] = useSearchParams()
  const withId = params.get('with') ?? ''
  const qc = useQueryClient()
  const [ready, setReady] = useState(false)
  const [gone, setGone] = useState(!withId)
  const player = useShownPlayer()
  const item = player.items[player.index] ?? null
  useAppLook()
  useEffect(() => {
    if (!withId) return
    return followPlayer(withId, {
      ready: () => setReady(true),
      saved: () => void qc.invalidateQueries({ queryKey: keys.me, exact: true }),
      gone: () => {
        setGone(true)
        window.close()
      },
    })
  }, [withId, qc])
  useOnSaved(savedInMini)
  useEffect(() => {
    document.title = item ? [item.artist, item.title].filter(Boolean).join(' · ') : 'Now playing'
  }, [item])
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>
    const soon = () => {
      clearTimeout(timer)
      timer = setTimeout(keepBounds, 400)
    }
    window.addEventListener('resize', soon)
    window.addEventListener('pagehide', keepBounds)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('resize', soon)
      window.removeEventListener('pagehide', keepBounds)
    }
  }, [])
  // The app's pages open in the window that plays; this one stays.
  const away = useBlocker(({ nextLocation }) => nextLocation.pathname !== '/mini')
  useEffect(() => {
    if (away.state !== 'blocked') return
    openInPlayer(away.location.pathname + away.location.search + away.location.hash)
    away.reset()
  }, [away])
  // (Now playing is always open here: its keys, its panel.)
  const view = useNowPlayingView()
  useEffect(() => {
    if (!view.open) openNowPlaying()
  }, [view.open])

  if (gone) return <Empty text="The window that plays has closed. You can close this one." />
  if (!ready) return <Empty text={null} />
  if (!item || player.libraryId === null) return <Empty text="Nothing playing" />
  return (
    <>
      <Playing player={player} item={item} libraryId={player.libraryId} panel={view.panel} />
      <Shortcuts />
      <QuickMenu />
      {player.error ? (
        <div className="fixed inset-x-3 bottom-3 z-50 flex justify-center">
          <Note text={player.error} action={{ label: 'OK', run: dismissError }} className="text-warn" />
        </div>
      ) : (
        player.note && (
          <div className="fixed inset-x-3 bottom-3 z-50 flex justify-center">
            <Note text={player.note} action={player.noteAction} />
          </div>
        )
      )}
    </>
  )
}

function Empty({ text }: { text: string | null }) {
  return (
    <div className="flex h-dvh flex-col items-center justify-center gap-3 p-4 text-center text-sm text-muted">
      <Mark className="size-10" />
      {text && <p>{text}</p>}
    </div>
  )
}

type Parts = { player: PlayerState; item: QueueItem; libraryId: number; panel: NowPlayingPanel | null }

function Playing(all: Parts) {
  const [w, h] = useWindowSize()
  const layout = miniLayout(w, h)
  return <MiniFrame large={layout === 'large'}>{(over) => <Laid {...all} w={w} h={h} layout={layout} over={over} />}</MiniFrame>
}

function Laid({ w, h, layout, over, ...all }: Parts & { w: number; h: number; layout: MiniLayout; over: boolean }) {
  const { player, item, libraryId, panel } = all
  const nothing = useCallback(() => undefined, [])
  if (layout === 'large')
    return <NowPlayingScreen player={player} item={item} libraryId={libraryId} open from={null} panel={panel} onGone={nothing} mini />
  if (layout === 'small') return <Small {...all} over={over} />
  const art = imageUrl(libraryId, item.thumb, 1200)
  return (
    <main aria-label="Now playing" className="fixed inset-0 overflow-hidden text-text">
      <div className="absolute inset-0 -z-10 bg-bg" aria-hidden>
        {art && <img src={art} alt="" className="size-full scale-125 object-cover opacity-80 blur-[50px] saturate-125" />}
        <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_30%_40%,color-mix(in_srgb,var(--color-bg)_35%,transparent),color-mix(in_srgb,var(--color-bg)_78%,transparent))]" />
      </div>
      {layout === 'tall' ? <Tall {...all} w={w} h={h} /> : <Wide {...all} w={w} h={h} />}
    </main>
  )
}

const menuFor = (item: QueueItem, libraryId: number): MenuTarget => ({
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

/** The panel in the cover's place (a broadcast's own is only in the large size). */
const inPlace = (panel: NowPlayingPanel | null) => (panel === 'broadcast' ? null : panel)

function Tall({ w, h, ...all }: Parts & { w: number; h: number }) {
  const { player, item, libraryId } = all
  const size = tallLayout(w, h)
  const panel = inPlace(all.panel)
  return (
    <div className="flex h-full flex-col px-5 pb-3.5">
      <div className="flex shrink-0 items-end justify-center" style={{ height: size.cover + Math.min(20, (w - size.cover) / 2) }}>
        {panel ? <InPlace {...all} panel={panel} /> : <Cover item={item} libraryId={libraryId} size={size.cover} />}
      </div>
      <div className="flex min-h-0 flex-1 flex-col justify-between pt-3.5">
        <Names item={item} libraryId={libraryId} centred={!panel} small={Boolean(panel)} />
        <Progress player={player} />
        <div className="flex items-center justify-center gap-6">
          <Transport player={player} />
        </div>
        {size.stars && (
          <div className="flex justify-center">
            <Rating item={item} libraryId={libraryId} size="size-7" />
          </div>
        )}
        {size.extras && <Extras {...all} panel={panel} />}
      </div>
    </div>
  )
}

/** Beside the cover, the rows stay together, level with its middle, as in Now playing. */
function Wide({ w, h, ...all }: Parts & { w: number; h: number }) {
  const { player, item, libraryId } = all
  const navigate = useNavigate()
  const size = wideLayout(w, h, Boolean(item.cover_of?.artist))
  const panel = inPlace(all.panel)
  const stars = <Rating item={item} libraryId={libraryId} size="size-6" />
  return (
    <div className="flex h-full items-center justify-center gap-6 pl-[18px] pr-5">
      <div className="flex h-full shrink-0 items-center" style={{ width: size.cover }}>
        {panel ? <InPlace {...all} panel={panel} /> : <Cover item={item} libraryId={libraryId} size={size.cover} />}
      </div>
      <div className="flex shrink-0 flex-col" style={{ width: size.width, gap: size.gap }}>
        {size.from && <PlayingFrom player={player} className="truncate" />}
        <Names item={item} libraryId={libraryId} small={Boolean(panel)} />
        {size.pills && (
          <div className="flex h-6 min-w-0 items-center gap-2">
            {size.together && <span className="mr-auto">{stars}</span>}
            <TrackPills libraryId={libraryId} item={item} panel={panel} />
          </div>
        )}
        {size.coverNote && item.cover_of && (
          <div className="flex h-6 min-w-0 items-center">
            <CoverNote cover={item.cover_of} go={navigate} />
          </div>
        )}
        <Progress player={player} />
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Transport player={player} />
          </div>
          {size.stars && !size.together && stars}
        </div>
        {size.extras && <Extras {...all} panel={panel} />}
      </div>
    </div>
  )
}

function Cover({ item, libraryId, size }: { item: QueueItem; libraryId: number; size: number }) {
  const art = imageUrl(libraryId, item.thumb, size > 320 ? 1200 : 640)
  return (
    <div
      className="pop-cover overflow-hidden rounded-xl bg-surface-2 shadow-[0_10px_34px_rgba(0,0,0,.35)]"
      {...menuProps(menuFor(item, libraryId))}
      style={{ width: size, height: size }}
    >
      {art && <img src={art} alt="" className="size-full object-cover" draggable={false} />}
    </div>
  )
}

/** The lyrics, the queue, or About, where the cover was. */
function InPlace({ player, item, libraryId, panel }: Parts & { panel: NowPlayingPanel }) {
  return (
    <div
      role="region"
      aria-label={PANELS.find((p) => p.panel === panel)?.label}
      className="size-full overflow-y-auto py-6 [mask-image:linear-gradient(transparent,#000_7%,#000_92%,transparent)] [scrollbar-width:none]"
    >
      {panel === 'about' ? (
        <About libraryId={libraryId} item={item} />
      ) : panel === 'lyrics' ? (
        <LyricsView libraryId={libraryId} item={item} player={player} />
      ) : (
        <QueueList player={player} pinned heading={false} saving={false} />
      )}
    </div>
  )
}

/** The artist, the track, and its album; with the lyrics, the queue, or About open, the small
 * cover beside them, which puts the big one back. */
function Names({ item, libraryId, centred = false, small }: { item: QueueItem; libraryId: number; centred?: boolean; small: boolean }) {
  const other = useControlled()
  const art = small ? imageUrl(libraryId, item.thumb, 160) : null
  return (
    <div className="flex min-w-0 items-center gap-3">
      {small && (
        <Tooltip content="Back to the cover">
          <button
            type="button"
            aria-label="Back to the cover"
            onClick={() => setPanel(null)}
            className="size-[58px] shrink-0 overflow-hidden rounded-lg bg-surface-2 shadow"
          >
            {art && <img src={art} alt="" className="size-full object-cover" />}
          </button>
        </Tooltip>
      )}
      <div className={`min-w-0 flex-1 ${centred ? 'text-center' : ''}`} {...menuProps(menuFor(item, libraryId))}>
        {other ? (
          <p className={`flex items-center gap-1.5 text-[13px] font-semibold leading-5 text-accent ${centred ? 'justify-center' : ''}`}>
            <PlayerIcon kind={other.kind} className="size-3.5 shrink-0" />
            <span className="truncate">Playing on {nameOf(other)}</span>
          </p>
        ) : (
          <p className="truncate text-[15px] leading-5 text-muted">{item.artist}</p>
        )}
        <h1 className="truncate text-lg font-bold leading-[25px]">{item.title}</h1>
        <p className="truncate text-[15px] italic leading-5 text-muted">
          {other && item.artist ? `${item.artist} · ` : ''}
          {item.album}
          {item.album && item.year != null && ` (${item.year})`}
        </p>
      </div>
    </div>
  )
}

function Rating({ item, libraryId, size }: { item: QueueItem; libraryId: number; size: string }) {
  return (
    <RateStars
      key={item.item_id}
      libraryId={libraryId}
      itemKey={item.item_key}
      value={item.user_rating}
      label={`Rate ${item.title}`}
      size={size}
      onRated={(r) => setItemRating(item.item_key, r)}
    />
  )
}

const PREVIOUS = 'M11.5 6v12L3 12zM21 6v12l-8.5-6z'
const NEXT = 'M12.5 6v12L21 12zM3 6v12l8.5-6z'

/** Previous, play, and next: round buttons, or (over the cover) plain ones. */
function Transport({ player, plain = false }: { player: PlayerState; plain?: boolean }) {
  const settings = usePlayerSettings()
  const busy = player.status === 'playing' || player.status === 'loading'
  const rules = player.station?.rules
  const [noBack, noSkip] = [Boolean(rules && !rules.back), Boolean(rules && !rules.skip)]
  const press = useLongPress(
    () => !noSkip && next('click'),
    () => !noSkip && next('hold'),
  )
  const side = `flex shrink-0 items-center justify-center rounded-full aria-disabled:cursor-not-allowed aria-disabled:opacity-40 ${
    plain ? 'size-9 text-white hover:bg-white/15' : 'size-[42px] border border-text/15 bg-surface/50 hover:bg-surface/80'
  }`
  return (
    <>
      <Tooltip content={noBack ? 'No going back on this radio' : 'Previous'}>
        <button
          type="button"
          aria-label="Previous"
          aria-disabled={noBack || undefined}
          onClick={() => !noBack && previous()}
          className={side}
        >
          <Glyph d={PREVIOUS} className="size-[18px]" />
        </button>
      </Tooltip>
      <Tooltip content={busy ? 'Pause' : 'Play'}>
        <button
          type="button"
          aria-label={busy ? 'Pause' : 'Play'}
          onClick={toggle}
          className={
            plain
              ? 'flex size-12 shrink-0 items-center justify-center rounded-full text-white hover:bg-white/15'
              : 'pop-btn flex size-14 shrink-0 items-center justify-center rounded-full bg-accent text-on-accent shadow-lg transition-transform hover:scale-105 hover:bg-accent-strong'
          }
        >
          <Glyph
            d={
              busy
                ? 'M7.2 5h1.6A1.2 1.2 0 0 1 10 6.2v11.6A1.2 1.2 0 0 1 8.8 19H7.2A1.2 1.2 0 0 1 6 17.8V6.2A1.2 1.2 0 0 1 7.2 5zM15.2 5h1.6A1.2 1.2 0 0 1 18 6.2v11.6a1.2 1.2 0 0 1-1.2 1.2h-1.6a1.2 1.2 0 0 1-1.2-1.2V6.2A1.2 1.2 0 0 1 15.2 5z'
                : 'M7 4.5v15l13-7.5z'
            }
            className={plain ? 'size-8' : 'size-6'}
          />
        </button>
      </Tooltip>
      <Tooltip content={noSkip ? 'No skipping on this radio' : nextTip(settings)}>
        <button type="button" aria-label="Next" aria-disabled={noSkip || undefined} {...press} className={side}>
          <Glyph d={NEXT} className="size-[18px]" />
        </button>
      </Tooltip>
    </>
  )
}

function Glyph({ d, className }: { d: string; className: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="currentColor" aria-hidden>
      <path d={d} />
    </svg>
  )
}

const PANELS: { panel: NowPlayingPanel; label: string; d: string }[] = [
  { panel: 'lyrics', label: 'Lyrics', d: 'M4 5h16v11H10l-4 4v-4H4z' },
  { panel: 'queue', label: 'Queue', d: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01' },
  { panel: 'about', label: 'About', d: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM12 11v5M12 8h.01' },
]

/** The last row: shuffle, repeat, what takes the cover's place, the DJ, and the track's menu. */
function Extras({ player, item, libraryId, panel }: Parts) {
  const other = useControlled()
  const like = radioLike(player)
  return (
    <div className="-mx-1.5 flex h-7 items-center justify-between">
      <IconButton
        label="Shuffle"
        on={player.shuffled}
        off={player.radio ? 'No shuffling on a radio: it chooses as it goes' : undefined}
        onClick={() => void toggleShuffle()}
        d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"
      />
      {/* (Repeat and the DJ are the window that plays' own: not while controlling another.) */}
      {!other && (
        <IconButton
          label={player.repeat === 'one' ? 'Repeat this track' : 'Repeat'}
          on={player.repeat !== 'off'}
          off={like ? 'No repeating on this radio: it plays on like a real one' : undefined}
          onClick={cycleRepeat}
          badge={player.repeat === 'one' ? '1' : undefined}
          d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3"
        />
      )}
      {PANELS.map((p) => (
        <IconButton
          key={p.panel}
          label={p.label}
          on={panel === p.panel}
          onClick={() => setPanel(panel === p.panel ? null : p.panel)}
          d={p.d}
        />
      ))}
      {!other && <DjButton />}
      <MoreButton target={menuFor(item, libraryId)} />
    </div>
  )
}

function IconButton({
  label,
  on = false,
  off,
  onClick,
  d,
  badge,
}: {
  label: string
  on?: boolean
  off?: string
  onClick: () => void
  d: string
  badge?: string
}) {
  return (
    <Tooltip content={off ?? label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={on}
        aria-disabled={off ? true : undefined}
        onClick={() => !off && onClick()}
        className={`relative flex size-9 items-center justify-center rounded-full ${off ? 'cursor-not-allowed text-muted opacity-40' : `hover:bg-surface/60 ${on ? 'text-accent' : 'text-muted hover:text-text'}`}`}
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
          <path d={d} />
        </svg>
        {badge && <span className="absolute text-[8px] font-bold">{badge}</span>}
      </button>
    </Tooltip>
  )
}

/** The smallest: the cover, filling the window. The buttons, the rating, and the names come over
 * it under the pointer (or the keyboard). */
function Small({ player, item, libraryId, over }: Parts & { over: boolean }) {
  const [w, h] = useWindowSize()
  const art = imageUrl(libraryId, item.thumb, 640)
  const done = player.duration ? Math.min(1, player.position / player.duration) : 0
  return (
    <main
      aria-label="Now playing"
      className="group/mini fixed inset-0 overflow-hidden bg-surface-2"
      {...menuProps(menuFor(item, libraryId))}
    >
      {art && <img src={art} alt="" className="size-full object-cover" draggable={false} />}
      <div
        className={`absolute inset-0 flex flex-col items-center justify-center gap-1.5 bg-black/50 text-white transition-opacity focus-within:opacity-100 group-hover/mini:opacity-100 motion-reduce:transition-none ${over ? '' : 'opacity-0'}`}
      >
        <div className="flex items-center gap-2">
          <Transport player={player} plain />
        </div>
        {h >= 150 && (
          <Over>
            <Rating item={item} libraryId={libraryId} size="size-[18px]" />
          </Over>
        )}
        {h >= 180 && w >= 140 && (
          <div className="absolute inset-x-3 bottom-2.5 text-center text-xs leading-4">
            <b className="block truncate">{item.title}</b>
            <span className="block truncate">{item.artist}</span>
          </div>
        )}
      </div>
      <div className="absolute inset-x-0 bottom-0 h-[3px] bg-black/40" aria-hidden>
        <div className="h-full bg-accent" style={{ width: `${done * 100}%` }} />
      </div>
    </main>
  )
}

/** (The stars' empty part shows over any cover.) */
function Over({ children }: { children: ReactNode }) {
  return <div className="drop-shadow-[0_1px_2px_rgba(0,0,0,.6)]">{children}</div>
}
