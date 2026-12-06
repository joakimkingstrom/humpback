import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react'
import { useNavigate } from 'react-router'
import { imageUrl, useActiveServer } from '../api/library'
import { fetchStations } from '../api/player'
import { usePlaylists, usePlexPlaylists, type Playlist } from '../api/playlists'
import { stationPicture, useRadioStations, type RadioStation } from '../api/radio'
import { deleteSession, sessionKeys, useSavedSessions, type SavedSession } from '../api/sessions'
import { showError, start, startStation, usePlayer } from '../player/engine'
import { pinFor, usePins, type Pin } from '../player/pins'
import { itemId, SECTION_NAMES, useSidebar, type Layout, type Section, type SectionId } from '../player/sidebar'
import { Select } from './Select'
import { Sizer } from './Sizer'
import { useWidth } from '../player/sidePanels'
import { useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { resumeSaved, sessionKind, sessionStamp } from '../player/sessions'
import { errorMessage } from '../api/client'
import { MoreButton } from './QuickMenu'
import { onTouchSwipe, TOUCH_EVENTS } from './swipeAway'
import { Tooltip } from './Tooltip'

/**
 * Play mode's sidebar (a Player setting, each person's own): the sessions saved for later,
 * what's pinned, the radios and the playlists. Narrowed ("the rail"), it's pictures only.
 * Narrow or wide, how wide (dragged at its right edge), and which sections are folded, is kept
 * per browser.
 */

const UI_KEY = 'plekstender-play-sidebar'
type RowSize = 's' | 'm' | 'l'
/** `rows`: how big its rows are. (`size` was the sizes before 5 Dec, a step smaller each.) */
type Ui = { rail: boolean; shut: Record<string, boolean>; rows?: RowSize }

/** How big its rows are, wide and narrow: the picture, the row, the words; and narrow, the
 * rail's width (the picture and 16px either side). */
const ROW_SIZES: Record<RowSize, { name: string; pic: number; vars: Record<string, string> }> = {
  s: { name: 'Small', pic: 34, vars: { '--sb-pic': '34px', '--sb-row': '44px', '--sb-title': '13px', '--sb-sub': '11.5px' } },
  m: { name: 'Medium', pic: 46, vars: { '--sb-pic': '46px', '--sb-row': '56px', '--sb-title': '14px', '--sb-sub': '12.5px' } },
  l: { name: 'Large', pic: 60, vars: { '--sb-pic': '60px', '--sb-row': '70px', '--sb-title': '15px', '--sb-sub': '13px' } },
}
const DEFAULT_ROWS: RowSize = 'm'

/** The narrowed sidebar's width for rows of a size, and the room either side of its header's
 * arrow and its widen button (to centre them, px). */
const railOf = (rows: RowSize) => {
  const rail = ROW_SIZES[rows].pic + 32
  const inside = rail - 2 * PAD
  return { rail, vars: { '--sb-rail-arrow': `${(inside - 14) / 2 - 0.5}px`, '--sb-rail-button': `${(inside - 32) / 2 - 0.5}px` } }
}

function loadUi(): Ui {
  try {
    const { size, ...kept } = JSON.parse(localStorage.getItem(UI_KEY) ?? '{}') as Partial<Ui> & { size?: RowSize }
    // (The old sizes, as the new ones that look the same: medium is the new small, large the
    // new medium; small is gone.)
    const rows = kept.rows ?? (size ? (size === 'l' ? 'm' : 's') : undefined)
    return { rail: false, shut: {}, ...kept, ...(rows ? { rows } : {}) }
  } catch {
    return { rail: false, shut: {} }
  }
}

const RADIO_COLOURS = ['#3987e5', '#d95926', '#199e70', '#c98500', '#8b5cf6', '#e24a8d']

/** One row: a picture and a name; what a click does, and the quick menu. */
type Entry = {
  id: string
  title: string
  subtitle?: string | null
  pic: string | null
  round?: boolean
  /** No picture: a radio's colour (with its icon), or a note. */
  colour?: string
  play: () => void
  open: () => void
  menu: MenuTarget
}

/** How long the sidebar takes to narrow or widen (ms). */
const MOVE_MS = 400

export function PlaySidebar() {
  const { active } = useActiveServer()
  const [ui, setUiState] = useState(loadUi)
  const [editing, setEditing] = useState(false)
  const width = useWidth('sidebar')
  // What it shows, as a rail or wide: narrowing, it stays wide (only less of it shows) until
  // it's as narrow as it goes, so it slides shut the way it slides open.
  const [railed, setRailed] = useState(ui.rail)
  const [moving, setMoving] = useState(false)
  const settle = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(settle.current), [])
  const setUi = (next: Ui) => {
    setUiState(next)
    localStorage.setItem(UI_KEY, JSON.stringify(next))
  }
  const narrow = (rail: boolean) => {
    setUi({ ...ui, rail })
    window.clearTimeout(settle.current)
    setMoving(true)
    if (!rail) setRailed(false)
    settle.current = window.setTimeout(() => {
      setRailed(rail)
      setMoving(false)
    }, MOVE_MS)
  }
  if (!active || !active.music_section_keys.length) return null
  const rows = ui.rows ?? DEFAULT_ROWS
  const rail = railOf(rows)
  return (
    <aside
      aria-label="Sidebar"
      data-narrow={ui.rail || undefined}
      className="group/sb side-panel isolate sticky top-[calc(3.5rem+1px)] hidden h-[calc(100dvh-3.5rem-1px-var(--np-bottom,0px))] shrink-0 self-start border-r border-border transition-[width] ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none md:block"
      style={
        { width: ui.rail ? rail.rail : width, transitionDuration: `${MOVE_MS}ms`, ...ROW_SIZES[rows].vars, ...rail.vars } as CSSProperties
      }
    >
      <div aria-hidden className="side-blur to-right" />
      {!ui.rail && <Sizer which="sidebar" edge="right" label="The sidebar's width" />}
      <div className="h-full overflow-y-auto overflow-x-hidden px-2.5 pb-6 pt-2.5">
        <div className="mb-0.5 flex justify-end gap-0.5">
          {!ui.rail && (
            <Tooltip content="Edit the sidebar">
              <button
                type="button"
                aria-label="Edit the sidebar"
                aria-pressed={editing}
                onClick={() => setEditing(!editing)}
                className={`flex size-8 items-center justify-center rounded-full hover:bg-surface-2 ${editing ? 'text-accent' : 'text-muted hover:text-text'}`}
              >
                <Icon d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
              </button>
            </Tooltip>
          )}
          {!ui.rail && editing && (
            // How big its rows are (kept in this browser, as its width is), while editing.
            <div className="flex items-center rounded-lg bg-surface-2 p-0.5" role="group" aria-label="The sidebar's size">
              {(Object.keys(ROW_SIZES) as RowSize[]).map((k) => (
                <Tooltip key={k} content={`${ROW_SIZES[k].name} rows`}>
                  <button
                    type="button"
                    aria-label={ROW_SIZES[k].name}
                    aria-pressed={rows === k}
                    onClick={() => setUi({ ...ui, rows: k })}
                    className={`h-6 w-7 rounded-md text-xs font-semibold ${rows === k ? 'bg-surface text-text shadow-sm' : 'text-muted hover:text-text'}`}
                  >
                    {k.toUpperCase()}
                  </button>
                </Tooltip>
              ))}
            </div>
          )}
          {/* (Narrowing, it glides to the middle of the narrow sidebar.) */}
          <Tooltip
            content={ui.rail ? 'Widen the sidebar' : 'Narrow the sidebar'}
            className={`${GLIDE} transition-[margin] group-data-[narrow]/sb:mr-[var(--sb-rail-button)]`}
          >
            <button
              type="button"
              aria-label={ui.rail ? 'Widen the sidebar' : 'Narrow the sidebar'}
              onClick={() => narrow(!ui.rail)}
              className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
            >
              <Icon d="M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9 4v16" />
            </button>
          </Tooltip>
        </div>
        {/* (Widening, as wide as it will be, so nothing squeezes as it's shown. Narrowing, what
            only shows wide fades out, and the rest moves to the middle with it.) */}
        <div style={{ width: moving && !railed && !ui.rail ? width - 2 * PAD - 1 : undefined }}>
          <Sidebar
            serverId={active.id}
            ui={{ ...ui, rail: railed }}
            setUi={(next) => setUi({ ...next, rail: ui.rail })}
            editing={editing && !ui.rail}
            onDoneEditing={() => setEditing(false)}
          />
        </div>
      </div>
    </aside>
  )
}

/** As it narrows, what only shows wide fades out (and, widening, in), and what moves to the
 * middle glides there, as long as the sidebar takes to narrow: when it's narrow, what it shows
 * then is just where it was, so nothing jumps. */
const FADE = 'transition-opacity duration-200 starting:opacity-0 group-data-[narrow]/sb:opacity-0'
const GLIDE = 'duration-[400ms] ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none'

/** The sidebar's padding (px). */
const PAD = 10

function Sidebar({
  serverId,
  ui,
  setUi,
  editing,
  onDoneEditing,
}: {
  serverId: number
  ui: Ui
  setUi: (ui: Ui) => void
  editing: boolean
  onDoneEditing: () => void
}) {
  const navigate = useNavigate()
  const { pins, toggle: togglePin } = usePins()
  const side = useSidebar()
  const sessions = useSavedSessions(serverId)
  const stations = useQuery({ queryKey: ['player', serverId, 'stations'], queryFn: () => fetchStations(serverId), staleTime: 10 * 60_000 })
  const playlists = usePlaylists(serverId)
  const inPlex = (playlists.data ?? []).filter((p) => p.plex_playlist_key !== null)
  const plexOnes = usePlexPlaylists(serverId).data ?? []

  const station = (key: string, title: string, i: number): Entry => {
    const play = () => void start(serverId, { kind: 'station', station: key }, title)
    return {
      id: `station:${key}`,
      title,
      subtitle: 'Radio',
      pic: null,
      colour: RADIO_COLOURS[i % RADIO_COLOURS.length],
      play,
      open: play,
      menu: { kind: 'station', serverId, station: key, title },
    }
  }
  const ours = useRadioStations(serverId).data ?? []
  const radio = (st: RadioStation): Entry => ({
    id: `radio:${st.id}`,
    title: st.name,
    subtitle: 'Your station',
    pic: stationPicture(serverId, st, 120),
    play: () => void startStation(serverId, { id: st.id, name: st.name, spec: st, rules: st.rules }),
    open: () => navigate(`/play/radios/${st.id}`),
    menu: { kind: 'radio', serverId, station: st, title: st.name },
  })
  const playlist = (id: number, title: string, thumb: string | null): Entry => {
    const p = inPlex.find((x) => x.id === id)
    const plexKey = p?.plex_playlist_key ?? null
    const play = () =>
      plexKey !== null ? void start(serverId, { kind: 'playlist', key: plexKey }, title) : showError(`${title} isn't in Plex yet.`)
    const pic = picture(serverId, thumb ?? (p ? playlistPicture(serverId, p) : null))
    return {
      id: `playlist:${id}`,
      title,
      subtitle: 'Playlist',
      pic,
      play,
      open: play,
      menu: { kind: 'playlist', serverId, id, plexKey, title, thumb: thumb ?? pic },
    }
  }
  // One of the person's other playlists in Plex (made in Plex or Plexamp, or imported).
  const plexPlaylist = (key: number, title: string, thumb: string | null): Entry => {
    const p = plexOnes.find((x) => x.key === key)
    const play = () => void start(serverId, { kind: 'playlist', key }, title)
    const pic = picture(serverId, thumb ?? p?.picture ?? null)
    return {
      id: `playlist:plex:${key}`,
      title,
      subtitle: p?.smart ? 'Smart playlist' : 'Playlist',
      pic,
      play,
      open: play,
      menu: { kind: 'playlist', serverId, id: null, plexKey: key, title, thumb: thumb ?? p?.picture ?? null },
    }
  }
  const pinned = (p: Pin, i: number): Entry | null => {
    const key = Number(p.key)
    switch (p.kind) {
      case 'album':
        return {
          id: `album:${p.key}`,
          title: p.title,
          subtitle: p.subtitle,
          pic: picture(serverId, p.thumb),
          play: () => void start(serverId, { kind: 'album', key }, p.title),
          open: () => navigate(`/library/albums/${key}`),
          menu: { kind: 'album', serverId, key, title: p.title, artist: p.subtitle, thumb: p.thumb },
        }
      case 'artist':
        return {
          id: `artist:${p.key}`,
          title: p.title,
          subtitle: 'Artist',
          pic: picture(serverId, p.thumb),
          round: true,
          play: () => void start(serverId, { kind: 'artist', key }, p.title),
          open: () => navigate(`/library/artists/${key}`),
          menu: { kind: 'artist', serverId, key, title: p.title, thumb: p.thumb },
        }
      case 'playlist':
        return p.key.startsWith('plex:')
          ? plexPlaylist(Number(p.key.slice(5)), p.title, p.thumb ?? null)
          : playlist(key, p.title, p.thumb ?? null)
      default: {
        // One of your stations (gone: not shown).
        if (p.key.startsWith('radio:')) {
          const st = ours.find((x) => `radio:${x.id}` === p.key)
          return st ? radio(st) : null
        }
        // (The same colour as in "Your radios".)
        const at = stations.data?.findIndex((x) => x.station === p.key) ?? -1
        return station(p.key, p.title, at >= 0 ? at : i)
      }
    }
  }

  const pinnedIds = new Set(pins.map(itemId))
  const hidden = new Set(side.layout.hidden)
  // Pinned, a thing leaves its own section; taken off (a swipe right), it's not shown.
  const keep = (e: Entry | null): e is Entry => e !== null && !pinnedIds.has(e.id) && !hidden.has(e.id)
  const swipes = (e: Entry, inPinned: boolean, inRecent: boolean) => {
    const pin = pinFor(e.menu)
    return inPinned
      ? { onRemove: () => pin && togglePin(pin), removes: 'Unpin' }
      : { onRemove: () => side.takeOff(e.id, inRecent), removes: 'Take it off', onPin: pin ? () => togglePin(pin) : undefined }
  }
  const row = (e: Entry, inPinned = false, inRecent = false) => (
    <Item key={e.id} entry={e} rail={ui.rail} {...swipes(e, inPinned, inRecent)} />
  )
  const radioEntries = [...ours.map(radio), ...(stations.data ?? []).map((x, i) => station(x.station, x.title, i))].filter(keep)
  const playlistEntries = [
    ...inPlex.map((x) => playlist(x.id, x.name, playlistPicture(serverId, x))),
    ...plexOnes.map((x) => plexPlaylist(x.key, x.title, x.picture ?? null)),
  ].filter(keep)
  // Recently played leaves out what's in the sidebar already (a shown section of radios or
  // playlists), as it does what's pinned: nothing twice.
  const shownIds = new Set(
    side.layout.sections
      .filter((s) => s.shown)
      .flatMap((s) => (s.id === 'radios' ? radioEntries : s.id === 'playlists' ? playlistEntries : []))
      .map((e) => e.id),
  )

  const body: Record<SectionId, { items: ReactNode[]; empty: string; add?: { label: string; to: string } }> = {
    sessions: {
      items: (sessions.data ?? []).map((x) => <SessionRow key={x.id} serverId={serverId} saved={x} rail={ui.rail} />),
      empty: '',
    },
    pinned: {
      items: pins.flatMap((p, i) => {
        const e = pinned(p, i)
        return e ? [row({ ...e, id: itemId(p) }, true)] : []
      }),
      empty: 'Pin artists, albums, playlists and radios from their menus, or swipe one left.',
    },
    recent: {
      items: side.recent
        .map((p, i) => {
          const e = pinned(p, i)
          return e && { ...e, id: itemId(p) }
        })
        .filter(keep)
        .filter((e) => !shownIds.has(e.id))
        .map((e) => row(e, false, true)),
      empty: 'The albums, playlists and radios you play.',
    },
    radios: {
      items: radioEntries.map((e) => row(e)),
      empty: stations.isPending ? '' : 'Plex has no radios for this library.',
      add: { label: 'A new station', to: '/play/radios/new' },
    },
    playlists: {
      items: playlistEntries.map((e) => row(e)),
      empty: playlists.isPending ? '' : 'No playlists in Plex yet.',
      add: { label: 'A new playlist', to: '/library/playlists/new' },
    },
  }

  const section = (s: Section) => {
    const { items, empty, add } = body[s.id]
    if (s.id === 'sessions' && !items.length) return null
    const title = SECTION_NAMES[s.id]
    const shut = Boolean(ui.shut[s.id])
    const shown = s.count ? items.slice(0, s.count) : items
    return (
      <section key={s.id} aria-label={title}>
        {/* (The same height wide and narrow; narrowing, the line between sections fades in, and
            the arrow glides to the middle.) */}
        <div className="relative mt-2.5 flex h-7 items-center before:absolute before:inset-x-1 before:-top-1 before:border-t before:border-border before:opacity-0 before:transition-opacity before:duration-300 group-data-[narrow]/sb:before:opacity-100">
          <Tooltip content={ui.rail ? title : null} className="min-w-0 flex-1">
            <button
              type="button"
              aria-expanded={!shut}
              aria-label={ui.rail ? title : undefined}
              onClick={() => setUi({ ...ui, shut: { ...ui.shut, [s.id]: !shut } })}
              className={`flex h-7 w-full min-w-0 items-center gap-1 rounded-md px-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted hover:text-text ${add && !ui.rail ? 'pr-7' : ''} ${GLIDE} transition-[padding] group-data-[narrow]/sb:pl-[var(--sb-rail-arrow)]`}
            >
              <Icon d="m6 9 6 6 6-6" className={`size-3.5 shrink-0 transition-transform ${shut ? '-rotate-90' : ''}`} />
              {!ui.rail && <span className={`truncate ${FADE}`}>{title}</span>}
            </button>
          </Tooltip>
          {/* (Over the header, not beside it: the header's as wide, wide or narrow.) */}
          {add && !ui.rail && (
            <Tooltip content={add.label} className="absolute right-0">
              <button
                type="button"
                aria-label={add.label}
                onClick={() => navigate(add.to)}
                className={`flex size-6 items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text ${FADE}`}
              >
                <Icon d="M12 5v14M5 12h14" className="size-3.5" />
              </button>
            </Tooltip>
          )}
        </div>
        {!shut && (
          <div className="grid gap-px">
            {shown.length
              ? shown
              : !ui.rail &&
                empty && (
                  // (Narrowing, it folds away; widening, it unfolds.)
                  <div
                    className={`grid grid-rows-[1fr] starting:grid-rows-[0fr] group-data-[narrow]/sb:grid-rows-[0fr] ${GLIDE} transition-[grid-template-rows]`}
                  >
                    <p className={`overflow-hidden px-2 text-xs text-muted ${FADE}`}>
                      <span className="block pb-2 pt-1">{empty}</span>
                    </p>
                  </div>
                )}
          </div>
        )}
      </section>
    )
  }

  return (
    <>
      {editing && <SidebarEditor layout={side.layout} onChange={side.setSections} onPutBack={side.putBack} onDone={onDoneEditing} />}
      {side.layout.sections.filter((s) => s.shown).map(section)}
    </>
  )
}

/** Edit the sidebar: which sections show, in what order, and how many items each. */
function SidebarEditor({
  layout,
  onChange,
  onPutBack,
  onDone,
}: {
  layout: Layout
  onChange: (next: Section[]) => void
  onPutBack: () => void
  onDone: () => void
}) {
  const list = layout.sections
  const put = (i: number, patch: Partial<Section>) => onChange(list.map((s, k) => (k === i ? { ...s, ...patch } : s)))
  const move = (i: number, by: -1 | 1) => {
    const next = [...list]
    ;[next[i], next[i + by]] = [next[i + by], next[i]]
    onChange(next)
  }
  const counts = [{ value: 0, label: 'All' }, ...[3, 5, 10, 20].map((n) => ({ value: n, label: String(n) }))]
  return (
    <div role="group" aria-label="Edit the sidebar" className="mb-2 rounded-xl border border-border bg-surface p-2 text-sm">
      <p className="px-1 pb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted">The sidebar</p>
      <ul className="grid gap-1">
        {list.map((s, i) => (
          <li key={s.id} className="flex items-center gap-1.5">
            <label className="flex min-w-0 flex-1 items-center gap-1.5">
              <input type="checkbox" checked={s.shown} onChange={(e) => put(i, { shown: e.target.checked })} />
              <span className="truncate text-[13px]">{SECTION_NAMES[s.id]}</span>
            </label>
            {s.id !== 'sessions' && (
              <Select
                label={`How many in ${SECTION_NAMES[s.id]}`}
                value={s.count ?? 0}
                options={counts}
                onChange={(n) => put(i, { count: n || null })}
              />
            )}
            <span className="flex shrink-0 flex-col">
              <button
                type="button"
                aria-label={`${SECTION_NAMES[s.id]} up`}
                disabled={i === 0}
                onClick={() => move(i, -1)}
                className="flex h-3.5 w-5 items-center justify-center rounded text-muted hover:text-text disabled:opacity-30"
              >
                <Icon d="m6 15 6-6 6 6" className="size-3" />
              </button>
              <button
                type="button"
                aria-label={`${SECTION_NAMES[s.id]} down`}
                disabled={i === list.length - 1}
                onClick={() => move(i, 1)}
                className="flex h-3.5 w-5 items-center justify-center rounded text-muted hover:text-text disabled:opacity-30"
              >
                <Icon d="m6 9 6 6 6-6" className="size-3" />
              </button>
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-2 px-1 text-xs text-muted">Swipe an item right to take it off, left to pin it.</p>
      <div className="mt-2 flex items-center justify-between gap-2 px-1">
        {layout.hidden.length > 0 ? (
          <button type="button" onClick={onPutBack} className="text-xs text-accent hover:underline">
            Put back the {layout.hidden.length} taken off
          </button>
        ) : (
          <span />
        )}
        <button
          type="button"
          onClick={onDone}
          className="rounded-full bg-accent px-3 py-1 text-xs font-semibold text-on-accent hover:bg-accent-strong"
        >
          Done
        </button>
      </div>
    </div>
  )
}

/** A pin's picture: Plex's (an album, an artist) or one of ours (a playlist's image). */
function picture(serverId: number, thumb: string | null | undefined): string | null {
  if (!thumb) return null
  return thumb.startsWith('/api/') ? thumb : imageUrl(serverId, thumb, 80)
}

/** A playlist's picture: its own image, else its first album cover (as Plex has it). */
function playlistPicture(serverId: number, p: Playlist): string | null {
  if (p.art?.applied) return `/api/servers/${serverId}/playlists/${p.id}/image?v=${p.art.applied}`
  const covers = (p.last_result as { covers?: string[] }).covers ?? []
  return covers[0] ?? null
}

/** How far a swipe goes before it counts (px). */
const SWIPE = 64

function Item({
  entry: e,
  rail,
  onRemove,
  removes = 'Take it off',
  onPin,
}: {
  entry: Entry
  rail: boolean
  onRemove?: () => void
  removes?: string
  onPin?: () => void
}) {
  const menu = useMenuOpeners(e.menu)
  const player = usePlayer()
  // A swipe (a finger, or the mouse held down and dragged): right takes it off, left pins it.
  const [dx, setDx] = useState(0)
  const drag = useRef<{ x: number; y: number; on: boolean; id: number } | null>(null)
  const dragged = useRef(false)
  const swipes = Boolean(onRemove || onPin)
  // A trackpad's sideways swipe too: wheel events (not passive, so the browser's back gesture
  // doesn't take it), let go once they stop.
  const rowEl = useRef<HTMLDivElement>(null)
  const ends = useRef({ onRemove, onPin })
  useEffect(() => {
    ends.current = { onRemove, onPin }
  })
  useEffect(() => {
    const el = rowEl.current
    if (!el || !swipes) return
    let x = 0
    let timer = 0
    const wheel = (ev: WheelEvent) => {
      if (Math.abs(ev.deltaX) <= Math.abs(ev.deltaY)) return
      ev.preventDefault()
      const { onRemove: right, onPin: left } = ends.current
      x = Math.max(left ? -120 : 0, Math.min(right ? 120 : 0, x - ev.deltaX))
      setDx(x)
      window.clearTimeout(timer)
      timer = window.setTimeout(() => {
        if (x > SWIPE) ends.current.onRemove?.()
        else if (x < -SWIPE) ends.current.onPin?.()
        x = 0
        setDx(0)
      }, 160)
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => {
      el.removeEventListener('wheel', wheel)
      window.clearTimeout(timer)
    }
  }, [swipes, rail])
  // A finger's swipe, by touch events (see `onTouchSwipe`): the mouse's is below.
  useEffect(() => {
    const el = rowEl.current
    if (!el || !swipes || rail || !TOUCH_EVENTS) return
    return onTouchSwipe(el, {
      move: (x) => {
        dragged.current = true
        setDx(Math.max(ends.current.onPin ? -120 : 0, Math.min(ends.current.onRemove ? 120 : 0, x)))
      },
      end: (x) => {
        if (x > SWIPE) ends.current.onRemove?.()
        else if (x < -SWIPE) ends.current.onPin?.()
        setDx(0)
        // (Not a tap, should one follow at once; often none does after a finger's swipe.)
        window.setTimeout(() => (dragged.current = false), 400)
      },
      cancel: () => {
        setDx(0)
        dragged.current = false
      },
    })
  }, [swipes, rail])
  const down = (ev: ReactPointerEvent) => {
    if (ev.button !== 0 || (TOUCH_EVENTS && ev.pointerType === 'touch')) return
    drag.current = { x: ev.clientX, y: ev.clientY, on: false, id: ev.pointerId }
    dragged.current = false
  }
  const move = (ev: ReactPointerEvent) => {
    const d = drag.current
    if (!d) return
    const x = ev.clientX - d.x
    if (!d.on) {
      if (Math.abs(ev.clientY - d.y) > 10) return void (drag.current = null) // (scrolling)
      if (Math.abs(x) < 8) return
      d.on = true
      try {
        ;(ev.currentTarget as HTMLElement).setPointerCapture?.(d.id)
      } catch {
        // (a pointer that's gone already: the swipe follows it anyway, while it's on the row)
      }
    }
    dragged.current = true
    setDx(Math.max(onPin ? -120 : 0, Math.min(onRemove ? 120 : 0, x)))
  }
  const up = (ev: ReactPointerEvent) => {
    if (TOUCH_EVENTS && ev.pointerType === 'touch') return // (its swipe goes by touch events)
    const d = drag.current
    drag.current = null
    if (d?.on) {
      if (dx > SWIPE) onRemove?.()
      else if (dx < -SWIPE) onPin?.()
    }
    setDx(0)
  }
  // (The click that ends a swipe isn't one.)
  // What a click on it does, for the pointer: a playlist or a Plex radio plays (it has no
  // page of its own here); an album, an artist or your station opens its page.
  const clicks = e.open === e.play ? 'play' : 'open'
  const click = (ev: ReactMouseEvent, then: () => void) => {
    if (dragged.current) {
      dragged.current = false
      return
    }
    if (!menu.tapped(ev)) then()
  }
  const playing = player.status !== 'idle' && player.label === e.title
  const shape = e.round ? 'rounded-full' : 'rounded-[5px]'
  const pic = (
    <span
      className={`pop-thumb relative block shrink-0 size-[var(--sb-pic,46px)] ${rail && playing ? `outline-2 outline-offset-2 outline-accent ${shape}` : ''}`}
    >
      {e.pic ? (
        <img src={e.pic} alt="" loading="lazy" draggable={false} className={`size-full object-cover ${shape}`} />
      ) : (
        <span
          className={`flex size-full items-center justify-center text-white ${shape}`}
          style={{ background: e.colour ? `radial-gradient(120% 90% at 20% 10%, ${e.colour}, #111 85%)` : 'var(--color-surface-2)' }}
        >
          <Icon
            d={
              e.colour
                ? 'M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4'
                : 'M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z'
            }
            className="size-4"
          />
        </span>
      )}
    </span>
  )
  if (rail)
    return (
      <Tooltip content={e.title} className="h-[var(--sb-row,56px)] items-center justify-center">
        <button
          type="button"
          aria-label={e.title}
          {...menu.props}
          onClick={(ev) => menu.tapped(ev) || e.open()}
          data-click={clicks}
          className="rounded-md"
        >
          {pic}
        </button>
      </Tooltip>
    )
  return (
    <div className="pop-swipe relative overflow-hidden rounded-lg">
      {dx !== 0 && (
        <span
          aria-hidden
          className={`absolute inset-0 flex items-center px-3 text-[11px] font-semibold uppercase tracking-wider ${dx > 0 ? 'justify-start bg-surface-2 text-muted' : 'justify-end bg-accent/20 text-accent'} ${Math.abs(dx) > SWIPE ? 'opacity-100' : 'opacity-60'}`}
        >
          {dx > 0 ? removes : 'Pin it'}
        </span>
      )}
      <div
        ref={rowEl}
        data-testid={swipes ? 'swipe-row' : undefined}
        // (Not the browser's own drag of its picture.)
        onDragStart={(ev) => ev.preventDefault()}
        data-playing={playing || undefined}
        className={`pop-row group relative flex h-[var(--sb-row,44px)] min-w-0 touch-pan-y items-center gap-2.5 rounded-lg px-1.5 hover:bg-surface-2/70 ${dx === 0 ? 'transition-transform' : 'bg-bg'}`}
        style={{ transform: dx ? `translateX(${dx}px)` : undefined }}
        // (Its own pointer handlers swipe it: only the right click here.)
        onContextMenu={menu.props.onContextMenu}
        onPointerDown={swipes ? down : undefined}
        onPointerMove={swipes ? move : undefined}
        onPointerUp={up}
        onPointerCancel={up}
      >
        <span className="relative">
          {pic}
          {!menu.twoTap && (
            <button
              type="button"
              aria-label={`Play ${e.title}`}
              onClick={(ev) => click(ev, e.play)}
              data-click="play"
              className={`absolute inset-0 flex items-center justify-center bg-black/50 text-white opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 ${e.round ? 'rounded-full' : 'rounded-[5px]'}`}
            >
              <svg viewBox="0 0 12 12" className="ml-0.5 size-3" aria-hidden>
                <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
              </svg>
            </button>
          )}
        </span>
        <button type="button" onClick={(ev) => click(ev, e.open)} data-click={clicks} className={`min-w-0 flex-1 text-left ${FADE}`}>
          <span className={`block truncate text-[length:var(--sb-title,13px)] font-medium ${playing ? 'text-accent' : ''}`}>{e.title}</span>
          {e.subtitle && <span className="block truncate text-[length:var(--sb-sub,11.5px)] text-muted">{e.subtitle}</span>}
        </button>
        {playing && (
          <span className={FADE}>
            <Bars moving={player.status === 'playing'} />
          </span>
        )}
        <span className="opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100 group-data-[narrow]/sb:!opacity-0">
          <MoreButton target={e.menu} className="size-7" />
        </span>
      </div>
    </div>
  )
}

/** What's playing: three little bars bouncing while it plays, a flat line while paused. */
function Bars({ moving }: { moving: boolean }) {
  return (
    <span
      aria-label={moving ? 'Playing' : 'Paused'}
      role="img"
      data-moving={moving || undefined}
      className="play-bars flex h-3.5 shrink-0 items-end gap-[2px]"
    >
      {[0, 1, 2].map((k) => (
        <i key={k} className="block h-full w-[3px] rounded-[1px] bg-accent" />
      ))}
    </span>
  )
}

/** A saved session: its date stamp; hovering shows what it was, the song and the next two. */
function SessionRow({ serverId, saved, rail }: { serverId: number; saved: SavedSession; rail: boolean }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [song, ...next] = saved.songs
  const refresh = () => qc.invalidateQueries({ queryKey: sessionKeys.all(serverId) })
  const resume = async () => {
    setBusy(true)
    try {
      await resumeSaved(serverId, saved)
    } catch (error) {
      showError(errorMessage(error))
    } finally {
      setBusy(false)
      void refresh()
    }
  }
  const forget = async () => {
    try {
      await deleteSession(serverId, saved.id)
    } catch (error) {
      showError(errorMessage(error))
    }
    void refresh()
  }
  const stamp = sessionStamp(saved.created_at)
  const tip = (
    <span className="block max-w-64 space-y-1 py-0.5 text-left">
      <span className="block font-semibold">
        {sessionKind(saved)}
        {saved.label ? `: ${saved.label}` : ''}
      </span>
      <span className="block">
        <span className="text-muted">Playing </span>
        {[song.artist, song.title].filter(Boolean).join(' · ')}
      </span>
      {next.length > 0 && (
        <span className="block">
          <span className="text-muted">Then </span>
          {next
            .slice(0, 2)
            .map((x) => [x.artist, x.title].filter(Boolean).join(' · '))
            .join(', ')}
        </span>
      )}
      <span className="block text-muted">Kept until {sessionStamp(saved.expires_at)}</span>
    </span>
  )
  return (
    <div className={`group flex items-center rounded-lg hover:bg-surface-2 ${rail ? 'justify-center' : ''}`}>
      <Tooltip content={tip} className="min-w-0 flex-1">
        <button
          type="button"
          disabled={busy}
          aria-label={`Resume the session from ${stamp}`}
          onClick={() => void resume()}
          data-click="play"
          className={`flex w-full min-w-0 items-center gap-2.5 px-1.5 py-1.5 text-left disabled:opacity-60 ${rail ? 'justify-center' : ''}`}
        >
          <span className={`flex shrink-0 items-center justify-center rounded-[5px] bg-surface-2 text-muted size-[var(--sb-pic,46px)]`}>
            <Icon d="M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z" className="size-4" />
          </span>
          {!rail && <span className={`truncate text-[length:var(--sb-title,13px)] font-medium tabular-nums ${FADE}`}>{stamp}</span>}
        </button>
      </Tooltip>
      {!rail && (
        <Tooltip content="Forget this session">
          <button
            type="button"
            aria-label={`Forget the session from ${stamp}`}
            onClick={() => void forget()}
            className="mr-1 flex size-7 items-center justify-center rounded-full text-muted opacity-0 transition-opacity hover:bg-bg hover:text-text group-hover:opacity-100 focus-visible:opacity-100 group-data-[narrow]/sb:!opacity-0"
          >
            <Icon d="M6 6l12 12M18 6 6 18" className="size-3.5" />
          </button>
        </Tooltip>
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
