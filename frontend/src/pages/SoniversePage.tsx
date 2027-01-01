import { useQuery } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router'
import { errorMessage } from '../api/client'
import { fetchPublicSoniverse, useSharing, type SoniverseShows } from '../api/sharing'
import { newArtistsPlaylist, soniverseTracks, useSoniverse } from '../api/soniverse'
import { Segmented } from '../components/Segmented'
import { Switch } from '../components/Switch'
import { Tooltip } from '../components/Tooltip'
import { Help, Notice, Spinner } from '../components/ui'
import { useLibrary } from '../components/useLibrary'
import { formatCount } from '../format'
import { showError } from '../player/engine'
import { start, startItemRadio, startStation } from '../player/playingOn'
import {
  comboOf,
  keysOf,
  MOVE_KEY_AS_IT_COMES,
  MOVE_KEY_CHOICES,
  shortcutFor,
  showModifier,
  SONIVERSE_KEY,
  useShortcuts,
  showKeys,
  type MoveKey,
  type ShortcutId,
} from '../player/shortcuts'
import { css, densColour, prepare, styleColour, type Genre, type MapArtist } from '../soniverse/colours'
import { centreMost, IS_MAC, SoniverseMap, type Colouring, type View } from '../soniverse/engine'
import { ShareSoniverse } from '../soniverse/ShareSoniverse'
import { NO_DIALS } from '../dials'
import { useInMyLibrary } from '../myLibrary/skyArtists'
import { MineMark } from '../myLibrary/MineMark'
import { useScrollLock } from '../scrollLock'
import { useStoredChoice } from '../storedChoice'

/** Library → Soniverse: the library's artists placed by what they sound like, in 3D or 2D. */
export function SoniversePage() {
  const { active, blocker } = useLibrary()
  if (blocker) return blocker
  return <Soniverse libraryId={active!.id} />
}

const PICK = IS_MAC ? '⌘' : 'Ctrl'

function Soniverse({ libraryId }: { libraryId: number }) {
  const map = useSoniverse(libraryId)
  const data = useMemo(() => (map.data?.state === 'ready' ? prepare(map.data) : null), [map.data])
  if (map.isPending) return <Spinner />
  if (map.isError) return <Notice tone="error">{errorMessage(map.error)}</Notice>
  if (map.data.state === 'unavailable')
    return (
      <Notice>
        The soniverse places artists by what Humpback’s own analysis hears in their tracks. This library isn’t one of Humpback’s own, so
        there’s nothing to place them by.
      </Notice>
    )
  if (!data || data.artists.length === 0)
    return (
      <Notice>
        Your soniverse is on its way. It’s worked out within an hour of the first tracks being analysed, then once a day as more are.{' '}
        <Link to="/settings/common/sonic/general" className="underline">
          See how far the analysis has got
        </Link>
        .
      </Notice>
    )
  return <Owners libraryId={libraryId} artists={data.artists} genres={data.genres} missing={map.data.missing ?? 0} />
}

/** The owner's: their shortcuts, and the key they move with, from their settings. */
function Owners(props: { libraryId: number; artists: MapArtist[]; genres: Genre[]; missing: number }) {
  const { keys, moveKey, setMoveKey } = useShortcuts()
  const linksOn = useSharing().data?.enabled === true
  const mine = useInMyLibrary(props.libraryId)
  return <MapView {...props} mine={mine} keys={keys} moveKey={moveKey} setMoveKey={setMoveKey} linksOn={linksOn} />
}

/**
 * A soniverse's link (/s/{token}), for anyone without signing in: the maker's map, with only
 * what the link shows. Looking around only: no playing, no playlists, and no names to find
 * when they're left out.
 */
export function SoniverseVisit({ token, by, shows }: { token: string; by: string; shows: SoniverseShows }) {
  const map = useQuery({
    queryKey: ['public-soniverse', token],
    queryFn: () => fetchPublicSoniverse(token),
    retry: false,
    staleTime: Infinity,
  })
  const data = useMemo(() => (map.data?.state === 'ready' ? prepare(map.data) : null), [map.data])
  const [moveKey, setMoveKey] = useStoredChoice<MoveKey>('soniverse:move', MOVE_KEY_CHOICES, MOVE_KEY_AS_IT_COMES)
  const keys = useMemo(() => keysOf({}), [])
  if (map.isPending) return <Spinner />
  if (map.isError) return <Notice tone="error">{errorMessage(map.error)}</Notice>
  if (!data || data.artists.length === 0) return <Notice>There’s nothing on this soniverse right now. Try again later.</Notice>
  return (
    <MapView
      libraryId={null}
      artists={data.artists}
      genres={data.genres}
      missing={0}
      keys={keys}
      moveKey={moveKey}
      setMoveKey={setMoveKey}
      visit={{ ...shows, by }}
    />
  )
}

type Keys = ReturnType<typeof useShortcuts>['keys']
/** A visitor's view: what the link shows, and whose it is. */
type Visit = SoniverseShows & { by: string }

const ICON = 'size-[17px]'
const iconProps = {
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 2,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
} as const

function MapView({
  libraryId,
  artists,
  genres,
  missing,
  keys,
  moveKey,
  setMoveKey,
  linksOn = false,
  mine = null,
  visit,
}: {
  libraryId: number | null
  artists: MapArtist[]
  genres: Genre[]
  missing: number
  keys: Keys
  moveKey: MoveKey
  setMoveKey: (k: MoveKey) => void
  /** Public links are on: the owner can share it. */
  linksOn?: boolean
  /** Who's in the owner's My library, when they've made one and see the whole server. */
  mine?: Set<number> | null
  visit?: Visit
}) {
  const page = useRef<HTMLDivElement>(null)
  const legend = useRef<HTMLDivElement>(null)
  const card = useRef<HTMLDivElement>(null)
  const hint = useRef<HTMLParagraphElement>(null)
  const [m, setMap] = useState<SoniverseMap | null>(null)
  const [, setTick] = useState(0)
  const [view, setView] = useStoredChoice<View>('soniverse:view', ['3d', '2d'], '3d')
  const [colour, setColour] = useStoredChoice<Colouring>('soniverse:colour', ['genre', 'density'], 'genre')
  const [bg, setBg] = useStoredChoice('soniverse:bg', ['black', 'white'], 'black')
  const [names, setNames] = useStoredChoice('soniverse:names', ['on', 'off'], 'on')
  // The genres panel: shown unless the screen's a phone's (it'd cover most of the map there).
  const [genresShown, setGenresShown] = useStoredChoice('soniverse:genres', ['on', 'off'], PHONE() ? 'off' : 'on')
  const [turning, setTurning] = useState(true)
  const [hidden, setHidden] = useState<Set<number>>(new Set())
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null)
  const [full, setFull] = useState(false)
  const [keysOpen, setKeysOpen] = useState(false)
  const [said, setSaid] = useState<ReactNode>(null)
  const [sharing, setSharing] = useState(false)
  const black = bg === 'black'
  const nameless = visit?.names === false

  // The map itself, made with its canvas; what the page chooses goes to it.
  const canvas = useCallback((el: HTMLCanvasElement | null) => {
    if (!el) return
    const made = new SoniverseMap(el)
    made.onChoice = () => setTick((t) => t + 1)
    made.onHover = (i, x, y) => setHover(i >= 0 ? { i, x, y } : null)
    made.obstacles = () =>
      [legend.current, card.current, hint.current].filter((e): e is HTMLDivElement => !!e).map((e) => e.getBoundingClientRect())
    setMap(made)
    return () => made.destroy()
  }, [])
  useEffect(() => {
    m?.setData(artists, genres)
  }, [m, artists, genres])
  useEffect(() => {
    if (!m) return
    m.setView(view)
    m.setOptions({ colour, black, names: names === 'on', turning, moveKey, nameless })
    m.setHidden(hidden)
  }, [m, view, colour, black, names, turning, moveKey, hidden, nameless])

  // Fullscreen: the map and everything on it.
  useEffect(() => {
    const on = () => setFull(document.fullscreenElement === page.current)
    document.addEventListener('fullscreenchange', on)
    return () => document.removeEventListener('fullscreenchange', on)
  }, [])
  const sayTimer = useRef(0)
  const say = useCallback((text: ReactNode) => {
    setSaid(text)
    window.clearTimeout(sayTimer.current)
    sayTimer.current = window.setTimeout(() => setSaid(null), 6000)
  }, [])
  // (A phone's browser may have no fullscreen for a page, an iPhone's among them: the map fills
  // the window instead.)
  const [filling, setFilling] = useState(false)
  const toggleFull = useCallback(() => {
    if (document.fullscreenElement) void document.exitFullscreen?.()
    else if (filling) setFilling(false)
    else if (page.current?.requestFullscreen) void page.current.requestFullscreen().catch(() => setFilling(true))
    else setFilling(true)
  }, [filling])
  const whole = full || filling
  // (The page under it stays put.)
  useScrollLock(filling)
  useEffect(() => {
    if (!filling) return
    const leave = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.querySelector('[role=dialog][aria-modal=true]')) setFilling(false)
    }
    window.addEventListener('keydown', leave)
    return () => window.removeEventListener('keydown', leave)
  }, [filling])

  // Keys: the soniverse's shortcuts (Settings → Play → Keyboard shortcuts), and F.
  useEffect(() => {
    const act = (id: ShortcutId | null) => {
      if (id === 'soniverseNames' && !nameless) setNames(names === 'on' ? 'off' : 'on')
      else if (id === 'soniverseTurn') setTurning(!turning)
      else if (id === 'soniverseWhole') m?.resetView()
      else return false
      return true
    }
    const onShortcut = (e: Event) => void act((e as CustomEvent<ShortcutId>).detail)
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null
      if (
        e.defaultPrevented ||
        e.repeat ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        el?.closest?.('input, textarea, [contenteditable="true"]')
      )
        return
      if (document.querySelector('[role=dialog][aria-modal=true]')) return
      if (e.key === 'f' || e.key === 'F') {
        e.preventDefault()
        toggleFull()
      } else if (visit) {
        // (The app's own shortcuts aren't on a link's page: the soniverse's, as they come.)
        const combo = comboOf(e)
        if (combo && act(shortcutFor(keys, combo))) e.preventDefault()
      }
    }
    window.addEventListener(SONIVERSE_KEY, onShortcut)
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener(SONIVERSE_KEY, onShortcut)
      window.removeEventListener('keydown', onKey, true)
    }
  }, [m, names, turning, setNames, toggleFull, visit, keys, nameless])

  const shown = artists.filter((a) => !hidden.has(a.gi)).length
  const overlay = black
    ? 'bg-[rgb(10_14_22/0.8)] text-[#e9eef5] [--o-muted:#9aa6b5] [--o-border:rgb(255_255_255/0.12)] [--o-hover:rgb(255_255_255/0.08)]'
    : 'bg-[rgb(255_255_255/0.88)] text-[#161b24] [--o-muted:#5b6574] [--o-border:rgb(0_0_0/0.12)] [--o-hover:rgb(0_0_0/0.05)]'
  const glass = `absolute rounded-xl border border-[var(--o-border)] shadow-lg backdrop-blur-md ${overlay}`
  const moveName = showModifier(moveKey)

  return (
    <div
      ref={page}
      className={`flex flex-col gap-3 ${
        filling
          ? 'fixed inset-0 z-50 bg-bg p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-[max(0.75rem,env(safe-area-inset-top))]'
          : full
            ? 'h-screen bg-bg p-3'
            : visit
              ? 'min-h-[480px] flex-1'
              : 'h-[calc(100dvh-12rem)] min-h-[480px]'
      }`}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="View"
          value={view}
          onChange={setView}
          options={[
            ['2d', '2D'],
            ['3d', '3D'],
          ]}
        />
        <Segmented
          label="Colour"
          prefix="Colour"
          value={colour}
          onChange={setColour}
          options={[
            ['genre', 'Genre'],
            ['density', 'Density'],
          ]}
        />
        {!nameless && (
          <FindArtist artists={artists} hidden={hidden} counts={!visit || visit.tracks} onPick={(i) => (m?.select(i), m?.flyTo(i))} />
        )}
        <span className="ml-auto flex items-center gap-1.5 text-sm text-muted">
          <span>
            {formatCount(shown)} {shown === 1 ? 'artist' : 'artists'}
          </span>
          {missing > 0 && (
            <>
              {' · '}
              <Help text="Artists whose tracks haven’t been analysed yet. They join the map the day after their analysis is done.">
                {formatCount(missing)} not on the map yet
              </Help>
            </>
          )}
        </span>
        <div className="flex items-center gap-1">
          {view === '3d' && (
            <ToolButton
              tip={turning ? `Stop turning (${showKeys(keys.soniverseTurn)})` : `Turn slowly (${showKeys(keys.soniverseTurn)})`}
              pressed={turning}
              onClick={() => setTurning(!turning)}
            >
              <svg className={ICON} {...iconProps}>
                <path d="M21 12a9 9 0 1 1-3-6.7" />
                <path d="M21 4v5h-5" />
              </svg>
            </ToolButton>
          )}
          <ToolButton tip={`Show the whole map (${showKeys(keys.soniverseWhole)})`} onClick={() => m?.resetView()}>
            <svg className={ICON} {...iconProps}>
              <circle cx="12" cy="12" r="3" />
              <circle cx="12" cy="12" r="8.5" />
            </svg>
          </ToolButton>
          <ToolButton
            tip="Go to the artist at the centre"
            onClick={() => {
              const i = centreMost(artists, hidden, view)
              if (i >= 0 && m) {
                m.select(i)
                m.flyTo(i)
              }
            }}
          >
            <svg className={ICON} {...iconProps}>
              <circle cx="12" cy="12" r="2" fill="currentColor" />
              <path d="M12 2.5v4M12 17.5v4M2.5 12h4M17.5 12h4" />
            </svg>
          </ToolButton>
          {!nameless && (
            <ToolButton
              tip={
                names === 'on'
                  ? `Hide artist names (${showKeys(keys.soniverseNames)})`
                  : `Show artist names (${showKeys(keys.soniverseNames)})`
              }
              pressed={names === 'on'}
              onClick={() => setNames(names === 'on' ? 'off' : 'on')}
            >
              <svg className="size-[18px]" {...iconProps}>
                <path d="M3.5 18 8 6l4.5 12M5.2 13.5h5.6" />
                <path d="M14.5 10.5a3 3 0 0 1 5.5 1.6V18M20 14.2c-4.2-.4-6 .6-6 2.1 0 2.2 4.6 2.4 6-.6" />
                {names === 'off' && <path d="M3 3l18 18" />}
              </svg>
            </ToolButton>
          )}
          <ToolButton
            tip={genresShown === 'on' ? 'Hide the genres' : 'Show the genres'}
            pressed={genresShown === 'on'}
            onClick={() => setGenresShown(genresShown === 'on' ? 'off' : 'on')}
          >
            <svg className={ICON} {...iconProps}>
              <rect x="3.5" y="5" width="4" height="4" rx="1" />
              <rect x="3.5" y="15" width="4" height="4" rx="1" />
              <path d="M11 7h9.5M11 17h9.5" />
            </svg>
          </ToolButton>
          <ToolButton tip={black ? 'White background' : 'Black background'} onClick={() => setBg(black ? 'white' : 'black')}>
            <svg className={ICON} {...iconProps}>
              <circle cx="12" cy="12" r="8.5" />
              <path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor" />
            </svg>
          </ToolButton>
          <div className="relative">
            <ToolButton tip="Mouse and keys" pressed={keysOpen} onClick={() => setKeysOpen(!keysOpen)}>
              <svg className="size-[18px]" {...iconProps} strokeWidth={1.9}>
                <rect x="2.5" y="6" width="19" height="12" rx="2.5" />
                <path d="M6.5 10h1M10.5 10h1M14.5 10h1M17.5 10h.5M7 14h10" />
              </svg>
            </ToolButton>
            {keysOpen && (
              <KeysPanel
                moveName={moveName}
                moveKey={moveKey}
                setMoveKey={setMoveKey}
                keys={keys}
                visiting={!!visit}
                nameless={nameless}
                onClose={() => setKeysOpen(false)}
              />
            )}
          </div>
          <ToolButton tip={whole ? 'Leave fullscreen (F)' : 'Fullscreen (F)'} onClick={toggleFull}>
            <svg className={ICON} {...iconProps}>
              <path d={whole ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5'} />
            </svg>
          </ToolButton>
          {linksOn && (
            <ToolButton tip="Share your soniverse" pressed={sharing} onClick={() => setSharing(true)}>
              <svg className={ICON} {...iconProps}>
                <circle cx="6" cy="12" r="2.5" />
                <circle cx="18" cy="6" r="2.5" />
                <circle cx="18" cy="18" r="2.5" />
                <path d="m8.2 10.8 7.6-3.6M8.2 13.2l7.6 3.6" />
              </svg>
            </ToolButton>
          )}
        </div>
      </div>
      {sharing && libraryId !== null && <ShareSoniverse libraryId={libraryId} onClose={() => setSharing(false)} />}

      <div
        className={`relative flex-1 overflow-hidden rounded-2xl border ${black ? 'border-border bg-black' : 'border-[#c9d3db] bg-white'}`}
      >
        <canvas
          ref={canvas}
          tabIndex={0}
          aria-label={`${visit ? `${visit.by}’s` : 'Your'} soniverse: artists placed by what they sound like`}
          className="absolute inset-0 size-full cursor-grab touch-none outline-none data-[dragging]:cursor-grabbing data-[over]:cursor-pointer"
        />
        <p ref={hint} className={`${glass} left-3 top-3 rounded-lg px-2.5 py-1 text-xs text-[var(--o-muted)]`}>
          {TOUCH()
            ? view === '3d'
              ? 'Drag to turn · pinch to zoom, and keep going to fly through · two fingers to move'
              : 'Drag to move · pinch to zoom · double-tap to zoom in'
            : view === '3d'
              ? `Drag to turn · ${moveName}-drag to move · scroll to zoom, and keep going to fly through`
              : 'Drag to move · scroll to zoom · double-click an artist to zoom in'}
        </p>
        {said && (
          <p role="status" className={`${glass} bottom-3 left-1/2 -translate-x-1/2 px-3 py-1.5 text-sm`}>
            {said}
          </p>
        )}
        {genresShown === 'on' && (
          <div ref={legend} className={`${glass} bottom-3 right-3 min-w-[210px] p-2`}>
            <Legend
              genres={genres}
              colour={colour}
              black={black}
              hidden={hidden}
              onToggle={(gi) => {
                const next = new Set(hidden)
                if (next.has(gi)) next.delete(gi)
                else next.add(gi)
                setHidden(next)
              }}
              onFocus={(gi) => {
                m?.setFocus(gi)
              }}
            />
          </div>
        )}
        {m && (m.sel >= 0 || m.picked.length > 1) && (
          <div ref={card} className={`${glass} bottom-3 left-3 w-[280px] px-3.5 py-3`}>
            <ArtistCard map={m} libraryId={libraryId} visit={visit} say={say} />
          </div>
        )}
        {hover && m && m.artists[hover.i] && (
          <HoverTip map={m} i={hover.i} x={hover.x} y={hover.y} colour={colour} visit={visit} mine={mine} />
        )}
      </div>
    </div>
  )
}

/** A screen worked with fingers, not a mouse. */
const TOUCH = () => window.matchMedia?.('(pointer: coarse)').matches === true

/** A phone-sized screen (as the app's layout has it). */
const PHONE = () => window.matchMedia?.('(max-width: 767px)').matches === true

/** An artist's name, or (a link without names) just "An artist". */
const nameOf = (a: MapArtist, visit?: Visit) => (visit?.names === false ? 'An artist' : a.name)

/** Their genre, style and (unless a link leaves them out) how many tracks they have. */
function about(g: Genre, a: MapArtist, visit?: Visit): string {
  const tracks = !visit || visit.tracks ? `${formatCount(a.tracks)} ${a.tracks === 1 ? 'track' : 'tracks'}` : null
  return [g.name, a.style, tracks].filter(Boolean).join(' · ')
}

/** An icon button of the toolbar, with its tooltip. */
function ToolButton({ tip, pressed, onClick, children }: { tip: string; pressed?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <Tooltip content={tip}>
      <button
        type="button"
        aria-label={tip}
        aria-pressed={pressed}
        onClick={onClick}
        className={`grid size-9 place-items-center rounded-full border ${pressed ? 'border-accent/60 text-accent' : 'border-border text-muted hover:text-text'} hover:bg-surface-2`}
      >
        {children}
      </button>
    </Tooltip>
  )
}

/** Finding an artist on the map: their name, then fly there. */
function FindArtist({
  artists,
  hidden,
  counts,
  onPick,
}: {
  artists: MapArtist[]
  hidden: Set<number>
  counts: boolean
  onPick: (i: number) => void
}) {
  const [q, setQ] = useState('')
  const [at, setAt] = useState(0)
  const found = useMemo(() => {
    const words = q.trim().toLocaleLowerCase()
    if (!words) return []
    const hits: [number, number][] = []
    artists.forEach((a, i) => {
      if (hidden.has(a.gi)) return
      const at = a.name.toLocaleLowerCase().indexOf(words)
      if (at >= 0) hits.push([at === 0 ? 0 : 1, i])
    })
    return hits
      .sort((x, y) => x[0] - y[0] || artists[y[1]].tracks - artists[x[1]].tracks)
      .slice(0, 8)
      .map(([, i]) => i)
  }, [q, artists, hidden])
  const pick = (i: number) => {
    onPick(i)
    setQ('')
  }
  return (
    <div className="relative">
      <input
        value={q}
        onChange={(e) => {
          setQ(e.target.value)
          setAt(0)
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') setAt((a) => Math.min(a + 1, found.length - 1))
          else if (e.key === 'ArrowUp') setAt((a) => Math.max(a - 1, 0))
          else if (e.key === 'Enter' && found[at] !== undefined) pick(found[at])
          else if (e.key === 'Escape') setQ('')
          else return
          e.preventDefault()
        }}
        placeholder="Find an artist"
        aria-label="Find an artist on the map"
        role="combobox"
        aria-expanded={found.length > 0}
        aria-controls="soniverse-found"
        className="pop-field w-56 rounded-full border border-border bg-surface-2 px-3.5 py-1.5 text-sm"
      />
      {found.length > 0 && (
        <ul
          id="soniverse-found"
          role="listbox"
          className="absolute left-0 top-full z-20 mt-1 w-72 rounded-xl border border-border glass bg-surface p-1 shadow-2xl"
        >
          {found.map((i, k) => (
            <li key={i} role="option" aria-selected={k === at}>
              <button
                type="button"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => pick(i)}
                className={`flex w-full items-baseline justify-between gap-3 rounded-lg px-2.5 py-1.5 text-left text-sm ${k === at ? 'bg-surface-2' : 'hover:bg-surface-2'}`}
              >
                <span className="truncate">{artists[i].name}</span>
                {counts && <span className="shrink-0 text-xs text-muted">{formatCount(artists[i].tracks)} tracks</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Legend({
  genres,
  colour,
  black,
  hidden,
  onToggle,
  onFocus,
}: {
  genres: Genre[]
  colour: Colouring
  black: boolean
  hidden: Set<number>
  onToggle: (gi: number) => void
  onFocus: (gi: number | null) => void
}) {
  const dens = colour === 'density'
  const swatch = (g: Genre) =>
    (g.styles.length ? g.styles.slice(0, 6) : [''])
      .map((_, si) => css(dens ? densColour(g, si, 0.65, black) : styleColour(g, si, black)))
      .concat(g.styles.length < 2 ? [css(dens ? densColour(g, 0, 0.65, black) : styleColour(g, 0, black))] : [])
      .join(',')
  const ramp = [0, 0.5, 1].map((t) => css(densColour(genres[0], 0, t, black))).join(',')
  return (
    <>
      <h3 aria-level={2} className="mx-1.5 mb-1.5 mt-0.5 flex items-center gap-1.5 text-xs font-semibold text-[var(--o-muted)]">
        {dens ? (
          <Help text="Each genre and its styles keep their colours: deeper where artists are crowded, paler where they’re spread out, the space between them included.">
            Genre, deeper where crowded
          </Help>
        ) : (
          'Genre'
        )}
      </h3>
      <ul onPointerLeave={() => onFocus(null)}>
        {genres.map((g, gi) =>
          g.count === 0 ? null : (
            <li key={g.key}>
              <Tooltip content={hidden.has(gi) ? `Show ${g.name}` : `Hide ${g.name}`} className="flex w-full">
                <button
                  type="button"
                  aria-pressed={!hidden.has(gi)}
                  onClick={() => onToggle(gi)}
                  onPointerEnter={() => onFocus(hidden.has(gi) ? null : gi)}
                  className={`flex w-full items-center gap-2.5 rounded-md px-1.5 py-[3px] text-left text-sm hover:bg-[var(--o-hover)] ${hidden.has(gi) ? 'opacity-40' : ''}`}
                >
                  <span
                    className={`h-2.5 w-[30px] shrink-0 rounded-full ${hidden.has(gi) ? 'grayscale' : ''}`}
                    style={{ background: `linear-gradient(90deg,${swatch(g)})` }}
                  />
                  {g.name}
                  <span className="ml-auto text-xs tabular-nums text-[var(--o-muted)]">{formatCount(g.count)}</span>
                </button>
              </Tooltip>
            </li>
          ),
        )}
      </ul>
      {dens && (
        <div className="mx-1.5 mb-0.5 mt-1.5 flex items-center gap-2 text-[11px] text-[var(--o-muted)]">
          <span>Spread out</span>
          <span className="h-1.5 flex-1 rounded-full" style={{ background: `linear-gradient(90deg,${ramp})` }} />
          <span>Crowded</span>
        </div>
      )}
    </>
  )
}

function HoverTip({
  map,
  i,
  x,
  y,
  colour,
  visit,
  mine,
}: {
  map: SoniverseMap
  i: number
  x: number
  y: number
  colour: Colouring
  visit?: Visit
  mine: Set<number> | null
}) {
  const a = map.artists[i]
  const g = map.genres[a.gi]
  const t = map.view === '3d' ? a.t3 : a.t2
  const crowd = colour === 'density' ? (t > 0.8 ? 'In a crowded cluster' : t < 0.3 ? 'Out on their own' : null) : null
  return (
    <div
      role="tooltip"
      style={{ position: 'fixed', left: Math.min(x + 14, window.innerWidth - 260), top: Math.min(y + 16, window.innerHeight - 80) }}
      className="pointer-events-none z-50 max-w-[250px] rounded-md border border-border bg-surface-2 px-2.5 py-1.5 text-xs text-text shadow-lg"
    >
      <b className="text-sm">{nameOf(a, visit)}</b>
      <br />
      <span className="text-muted">{about(g, a, visit)}</span>
      {crowd && (
        <>
          <br />
          <span className="text-muted">{crowd}</span>
        </>
      )}
      {mine && <MineMark inside={mine.has(a.key)} />}
    </div>
  )
}

const roundButton = 'grid size-8 place-items-center rounded-full border border-[var(--o-border)] hover:bg-[var(--o-hover)]'

/** The chosen artist (who they sound most like, and what to do with them), or several. */
function ArtistCard({
  map,
  libraryId,
  visit,
  say,
}: {
  map: SoniverseMap
  libraryId: number | null
  visit?: Visit
  say: (text: ReactNode) => void
}) {
  const navigate = useNavigate()
  const A = map.artists
  // Who they sound most like: folded away at first on a phone, where the card has little room.
  const [alike, setAlike] = useStoredChoice('soniverse:alike', ['open', 'shut'], PHONE() ? 'shut' : 'open')
  const close = (
    <button
      type="button"
      aria-label="Clear the choice"
      onClick={() => map.select(-1)}
      className={`${roundButton} absolute right-2.5 top-2.5`}
    >
      <svg className="size-3.5" {...iconProps} strokeWidth={2.4}>
        <path d="M6 6l12 12M18 6 6 18" />
      </svg>
    </button>
  )
  if (map.picked.length > 1) return <ManyCard map={map} libraryId={libraryId} visit={visit} say={say} close={close} />
  const a = A[map.sel]
  if (!a) return null
  const g = map.genres[a.gi]
  return (
    <>
      {close}
      <h2 className="pr-8 font-display text-lg font-bold leading-tight">{nameOf(a, visit)}</h2>
      <p className="mt-0.5 text-sm text-[var(--o-muted)]">{about(g, a, visit)}</p>
      {a.near.length > 0 && visit?.names !== false && (
        <>
          <h4 className="mb-1 mt-3 text-xs font-semibold text-[var(--o-muted)]">
            <button
              type="button"
              aria-expanded={alike === 'open'}
              onClick={() => setAlike(alike === 'open' ? 'shut' : 'open')}
              className="-mx-1 flex items-center gap-1 rounded-md px-1 py-0.5 hover:bg-[var(--o-hover)]"
            >
              Sounds most like
              <svg className={`size-3 transition-transform ${alike === 'open' ? 'rotate-180' : ''}`} {...iconProps} strokeWidth={2.4}>
                <path d="M6 9l6 6 6-6" />
              </svg>
            </button>
          </h4>
          <ol hidden={alike !== 'open'}>
            {a.near.slice(0, 5).map((j) => (
              <li key={j}>
                <button
                  type="button"
                  onClick={() => {
                    map.select(j)
                    map.flyTo(j)
                  }}
                  className="flex w-full items-center gap-2.5 rounded-md px-1 py-[3px] text-left text-sm hover:bg-[var(--o-hover)]"
                >
                  <Dot />
                  <span className="truncate">{A[j].name}</span>
                </button>
              </li>
            ))}
          </ol>
        </>
      )}
      <div className="mt-3 flex gap-1.5">
        {libraryId !== null && (
          <>
            <CardButton tip="Open the artist" onClick={() => navigate(`/library/artists/${a.key}`)}>
              <svg className="size-4" {...iconProps}>
                <circle cx="12" cy="8" r="4" />
                <path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6" />
              </svg>
            </CardButton>
            <CardButton tip="Play the artist" onClick={() => void start(libraryId, { kind: 'artist', key: a.key }, a.name)}>
              <PlayIcon />
            </CardButton>
            <CardButton tip="Start a radio from the artist" onClick={() => void startItemRadio(libraryId, 'artist', a.key, a.name)}>
              <RadioIcon />
            </CardButton>
          </>
        )}
        <CardButton tip="Fly there" onClick={() => map.flyTo(map.sel)}>
          <svg className="size-4" {...iconProps}>
            <circle cx="12" cy="12" r="7" />
            <path d="M12 2v4M12 18v4M2 12h4M18 12h4" />
          </svg>
        </CardButton>
      </div>
    </>
  )
}

function ManyCard({
  map,
  libraryId,
  visit,
  say,
  close,
}: {
  map: SoniverseMap
  libraryId: number | null
  visit?: Visit
  say: (text: ReactNode) => void
  close: ReactNode
}) {
  const navigate = useNavigate()
  const [making, setMaking] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const A = map.artists
  const nameless = visit?.names === false
  const ids = map.picked
  const ways = map.paths
  const all = map.everyone()
  const picks = new Set(ids)
  const extras = all.filter((j) => !picks.has(j))
  const more = map.similarCount()
  // The ways joined up where one starts where the last ended: A to B to C.
  const stops: number[] = []
  ways.forEach((w, k) => {
    if (k === 0 || ways[k - 1].b !== w.a) stops.push(w.a)
    stops.push(w.b)
  })
  const chained = ways.length > 0 && ways.every((w, k) => k === 0 || ways[k - 1].b === w.a)
  const byGenre = map.genres
    .map((g, gi) => [g.name, ids.filter((j) => A[j].gi === gi).length] as const)
    .filter(([, c]) => c)
    .sort((x, y) => y[1] - x[1])
  const suggested = chained
    ? stops.map((j) => A[j].name).join(' to ')
    : ways.length
      ? `${A[ways[0].a].name} to ${A[ways[0].b].name} and ${ways.length - 1} more`
      : ids.length === 2
        ? `${A[ids[0]].name} and ${A[ids[1]].name}`
        : `${A[ids[0]].name}, ${A[ids[1]].name}, and ${ids.length - 2} more`
  const keys = all.map((j) => A[j].key)
  const label = suggested.length > 60 ? `${suggested.slice(0, 57)}…` : suggested

  const make = async (name: string) => {
    if (libraryId === null) return
    setBusy(true)
    try {
      const made = await newArtistsPlaylist(libraryId, name.trim().slice(0, 200) || 'Soniverse', keys)
      setMaking(null)
      say(
        <>
          Made “{made.name}”.{' '}
          <button type="button" className="underline" onClick={() => navigate(`/library/playlists/${made.id}/songs`)}>
            Open it
          </button>
        </>,
      )
    } catch (e) {
      say(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  const play = async () => {
    if (libraryId === null) return
    try {
      const tracks = await soniverseTracks(libraryId, keys)
      if (!tracks.length) return say('None of their tracks can be played.')
      await start(libraryId, { kind: 'songs', item_keys: tracks }, label)
    } catch (e) {
      showError(errorMessage(e))
    }
  }
  const radio = () =>
    libraryId !== null &&
    void startStation(libraryId, {
      id: null,
      name: `${label} radio`.slice(0, 60),
      spec: {
        source: { kind: 'artist', ref: keys[0], refs: keys.slice(0, 500) },
        dj: 'bridge',
        left_out: [],
        dials: { ...NO_DIALS },
        own_dials: {},
        instrument: null,
        without: [],
      },
      rules: { queue: 'shown', skip: true, back: true },
    })

  return (
    <>
      {close}
      <h2 className="pr-8 font-display text-lg font-bold leading-tight">
        {formatCount(ids.length)} artists
        {extras.length > 0 && <span className="text-base font-medium text-[var(--o-muted)]"> + {formatCount(extras.length)}</span>}
      </h2>
      <p className="mt-0.5 text-sm text-[var(--o-muted)]">
        {chained && !nameless
          ? `From ${stops.map((j) => A[j].name).join(' to ')}, and the artists on the way`
          : ways.length
            ? ways.length === 1
              ? 'A way, and the artists on it'
              : `${ways.length === 2 ? 'Two' : ways.length} ways, and the artists on them`
            : byGenre.map(([g, c]) => `${g} ${c}`).join(' · ')}
      </p>
      <div className="mt-2.5 max-h-[230px] overflow-auto">
        <ol>
          {ids.map((j) => (
            <li key={j} className="flex items-center">
              <button
                type="button"
                onClick={() => map.flyTo(j)}
                className="flex min-w-0 flex-1 items-center gap-2.5 rounded-md px-1 py-[3px] text-left text-sm hover:bg-[var(--o-hover)]"
              >
                <Dot />
                <span className="truncate">{nameOf(A[j], visit)}</span>
              </button>
              <Tooltip content="Take them out">
                <button
                  type="button"
                  aria-label={`Take ${nameOf(A[j], visit)} out`}
                  onClick={() => map.toggle(j)}
                  className="grid size-6 shrink-0 place-items-center rounded-full text-[var(--o-muted)] hover:bg-[var(--o-hover)]"
                >
                  <svg className="size-3" {...iconProps} strokeWidth={2.6}>
                    <path d="M6 6l12 12M18 6 6 18" />
                  </svg>
                </button>
              </Tooltip>
            </li>
          ))}
        </ol>
        {extras.length > 0 && (
          <>
            <h4 className="mb-0.5 mt-2.5 text-xs font-semibold text-[var(--o-muted)]">Sound like them · {formatCount(extras.length)}</h4>
            <ol>
              {extras.map((k) => (
                <li key={k}>
                  <button
                    type="button"
                    onClick={() => map.flyTo(k)}
                    className="flex w-full items-center gap-2.5 rounded-md px-1 py-[3px] text-left text-sm hover:bg-[var(--o-hover)]"
                  >
                    <Dot small />
                    <span className="truncate">{nameOf(A[k], visit)}</span>
                  </button>
                </li>
              ))}
            </ol>
          </>
        )}
      </div>
      <div className="mt-2.5 flex items-center justify-between gap-3 border-t border-[var(--o-border)] pt-2.5 text-sm">
        <span id="soniverse-similar">
          Add the artists that sound like them
          <small className="block text-xs text-[var(--o-muted)]">{more ? `${formatCount(more)} more artists` : 'None to add'}</small>
        </span>
        <Switch on={map.withSimilar} onChange={(on) => map.setWithSimilar(on)} labelledBy="soniverse-similar" />
      </div>
      {libraryId === null ? null : making !== null ? (
        <form
          className="mt-3 flex flex-wrap gap-1.5"
          onSubmit={(e) => {
            e.preventDefault()
            void make(making)
          }}
        >
          <input
            autoFocus
            value={making}
            onChange={(e) => setMaking(e.target.value)}
            onKeyDown={(e) => e.key === 'Escape' && setMaking(null)}
            aria-label="Playlist name"
            maxLength={200}
            className="w-full rounded-lg border border-[var(--o-border)] bg-transparent px-2.5 py-1.5 text-sm outline-none focus:border-accent"
          />
          <button
            type="submit"
            disabled={busy}
            className="rounded-full bg-accent px-3 py-1.5 text-sm font-semibold text-on-accent disabled:opacity-50"
          >
            Create the playlist
          </button>
          <button
            type="button"
            onClick={() => setMaking(null)}
            className="rounded-full border border-[var(--o-border)] px-3 py-1.5 text-sm"
          >
            Cancel
          </button>
        </form>
      ) : (
        <div className="mt-3 flex gap-1.5">
          <CardButton tip="Create a playlist of these artists" onClick={() => setMaking(suggested.slice(0, 200))}>
            <svg className="size-4" {...iconProps}>
              <path d="M4 6h11M4 11h11M4 16h7M18 13v8M14 17h8" />
            </svg>
          </CardButton>
          <CardButton tip="Play them, shuffled" onClick={() => void play()}>
            <PlayIcon />
          </CardButton>
          <CardButton tip="Start a radio from them" onClick={radio}>
            <RadioIcon />
          </CardButton>
        </div>
      )}
    </>
  )
}

function CardButton({ tip, onClick, children }: { tip: string; onClick: () => void; children: ReactNode }) {
  return (
    <Tooltip content={tip}>
      <button type="button" aria-label={tip} onClick={onClick} className={roundButton}>
        {children}
      </button>
    </Tooltip>
  )
}

function Dot({ small = false }: { small?: boolean }) {
  return (
    <span
      className={`shrink-0 rounded-full bg-current ${small ? 'ml-1 mr-px size-1.5 opacity-85' : 'ml-[3px] size-2 shadow-[0_0_0_2px_var(--o-bg,transparent),0_0_0_3px_currentColor]'}`}
    />
  )
}

const PlayIcon = () => (
  <svg className="size-4" viewBox="0 0 24 24" fill="currentColor">
    <path d="M8 5v14l11-7z" />
  </svg>
)
const RadioIcon = () => (
  <svg className="size-4" {...iconProps}>
    <circle cx="12" cy="12" r="2" />
    <path d="M8.5 15.5a5 5 0 0 1 0-7M15.5 8.5a5 5 0 0 1 0 7M5.6 18.4a9 9 0 0 1 0-12.8M18.4 5.6a9 9 0 0 1 0 12.8" />
  </svg>
)

function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="rounded-md border border-border bg-surface-2 px-1.5 py-px font-sans text-xs font-semibold">{children}</kbd>
}

/** Mouse and keys: how to get about, and the key held to drag the map around. */
function KeysPanel({
  moveName,
  moveKey,
  setMoveKey,
  keys,
  visiting,
  nameless,
  onClose,
}: {
  moveName: string
  moveKey: MoveKey
  setMoveKey: (k: MoveKey) => void
  keys: Keys
  visiting: boolean
  nameless: boolean
  onClose: () => void
}) {
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (!panel.current?.parentElement?.contains(e.target as Node)) onClose()
    }
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', esc)
    }
  }, [onClose])
  const rows: [string, ReactNode][] = [
    ['Turn (3D)', 'Drag · arrow keys'],
    [
      'Move',
      <>
        <Kbd>{moveName}</Kbd> + drag · right-drag
      </>,
    ],
    [
      'Choose another artist too',
      <>
        <Kbd>{PICK}</Kbd> + click
      </>,
    ],
    [
      'Choose the artists on the way',
      <>
        <Kbd>Shift</Kbd> + click
      </>,
    ],
    [
      'Go on to another artist',
      <>
        <Kbd>Shift</Kbd> <Kbd>{PICK}</Kbd> + click
      </>,
    ],
    [
      'Zoom, and fly through',
      <>
        Scroll · <Kbd>+</Kbd> <Kbd>−</Kbd>
      </>,
    ],
    ['Fly to an artist', 'Double-click'],
    ['Show the whole map', <Kbd key="w">{showKeys(keys.soniverseWhole)}</Kbd>],
    ...(nameless ? [] : [['Show or hide artist names', <Kbd key="n">{showKeys(keys.soniverseNames)}</Kbd>] as [string, ReactNode]]),
    ['Fullscreen', <Kbd key="f">F</Kbd>],
  ]
  return (
    <div
      ref={panel}
      role="dialog"
      aria-label="Mouse and keys"
      className="absolute right-0 top-full z-30 mt-2 w-[340px] rounded-xl border border-border glass bg-surface p-3.5 text-sm shadow-2xl"
    >
      <h3 aria-level={2} className="mb-2 font-semibold">
        Mouse and keys
      </h3>
      <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1.5">
        {rows.map(([what, how]) => (
          <div key={what} className="contents">
            <dt className="text-muted">{what}</dt>
            <dd className="text-right">{how}</dd>
          </div>
        ))}
        <dt className="self-center text-muted">Key to move with</dt>
        <dd className="text-right">
          <Segmented
            size="sm"
            label="Key to move with"
            value={moveKey}
            onChange={setMoveKey}
            options={MOVE_KEY_CHOICES.map((k) => [k, showModifier(k)])}
          />
        </dd>
      </dl>
      {!visiting && (
        <p className="mt-3 text-xs text-muted">
          Change these with the other keyboard shortcuts, in{' '}
          <Link to="/settings/play/shortcuts" className="underline">
            Settings
          </Link>
          .
        </p>
      )}
    </div>
  )
}
