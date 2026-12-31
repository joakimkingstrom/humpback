import { useQueryClient } from '@tanstack/react-query'
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
  type TouchEvent as ReactTouchEvent,
} from 'react'
import { useNavigate } from 'react-router'
import { useSetPreferences } from '../api/hooks'
import { imageUrl, useActiveLibrary } from '../api/library'
import { usePlaylists, useOtherPlaylists, type Playlist } from '../api/playlists'
import { orderStations, radioKeys, stationPicture, useRadioStations, type RadioStation } from '../api/radio'
import { deleteSession, sessionKeys, useSavedSessions, type SavedSession } from '../api/sessions'
import { hideNote, showError, showNote, usePlayer } from '../player/engine'
import { start, startStation } from '../player/playingOn'
import { MOST_PINS, pinFor, usePins, type Pin } from '../player/pins'
import { inOrder, itemId, refill, SECTION_NAMES, useSidebar, type Layout, type Section, type SectionId } from '../player/sidebar'
import { Select } from './Select'
import { Sizer } from './Sizer'
import { useWidth } from '../player/sidePanels'
import { useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { resumeSaved, sessionKind, sessionStamp } from '../player/sessions'
import { errorMessage } from '../api/client'
import { MoreButton } from './QuickMenu'
import { useSidebarDrag, type DragList, type Dragged, type Target } from './sidebarDrag'
import { useSwipeAway, type Upright } from './swipeAway'
import { Tooltip } from './Tooltip'
import { Button } from './ui'
import { GLIDE_MS, slidePage } from './pageGlide'
import { frameGlass } from './looks'

/**
 * Play mode's sidebar (a Player setting, each person's own): the sessions saved for later,
 * what's pinned, the radios and the playlists. Narrowed ("the rail"), it's pictures only.
 * What's pinned, the radios and the playlists can be dragged about it (see sidebarDrag).
 * Narrow or wide, how wide (dragged at its right edge), and which sections are folded, is kept
 * per browser.
 */

const UI_KEY = 'humpback-play-sidebar'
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
const MOVE_MS = GLIDE_MS

export function PlaySidebar() {
  const { active } = useActiveLibrary()
  const [ui, setUiState] = useState(loadUi)
  const [editing, setEditing] = useState(false)
  // (What dragging draws over.)
  const [frame, setFrame] = useState<HTMLElement | null>(null)
  const width = useWidth('sidebar')
  // What it shows, as a rail or wide: narrowing, it stays wide (only less of it shows) until
  // it's as narrow as it goes, so it slides shut the way it slides open.
  const [railed, setRailed] = useState(ui.rail)
  const [moving, setMoving] = useState(false)
  const settle = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(settle.current), [])
  // The page beside it slides over as it narrows or widens (laid out once, not on every frame).
  const slid = useRef<(() => void) | null>(null)
  useLayoutEffect(() => {
    slid.current?.()
    slid.current = null
  }, [ui.rail])
  const setUi = (next: Ui) => {
    setUiState(next)
    localStorage.setItem(UI_KEY, JSON.stringify(next))
  }
  const narrow = (rail: boolean) => {
    slid.current = slidePage(MOVE_MS, frame)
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
  const wide = ui.rail ? rail.rail : width
  return (
    // The room it takes beside the page: its new width at once, as it starts to narrow or widen
    // (narrowing, it's wider than its room until it's done).
    <div className="hidden shrink-0 md:block" style={{ width: wide }}>
      <aside
        ref={setFrame}
        aria-label="Sidebar"
        data-narrow={ui.rail || undefined}
        className={`group/sb side-panel ${frameGlass} isolate sticky top-[calc(3.5rem+1px)] h-[calc(100dvh-3.5rem-1px-var(--np-bottom,0px))] border-r border-border`}
        style={{ width: wide, ...ROW_SIZES[rows].vars, ...rail.vars } as CSSProperties}
      >
        <div aria-hidden className="side-blur to-right" />
        {!ui.rail && <Sizer which="sidebar" edge="right" label="The sidebar’s width" />}
        <div data-sidebar-scroll className="h-full overflow-y-auto overflow-x-hidden px-2.5 pb-6 pt-2.5">
          <div className="mb-0.5 flex justify-end gap-0.5">
            {!ui.rail && (
              <Tooltip content="Edit the sidebar">
                <button
                  type="button"
                  aria-label="Edit the sidebar"
                  aria-pressed={editing}
                  onClick={() => setEditing(!editing)}
                  className={`pop-round flex size-8 items-center justify-center rounded-full hover:bg-surface-2 ${editing ? 'text-accent' : 'text-muted hover:text-text'}`}
                >
                  <Icon d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
                </button>
              </Tooltip>
            )}
            {!ui.rail && editing && (
              // How big its rows are (kept in this browser, as its width is), while editing.
              <div className="pop-seg flex items-center rounded-lg bg-surface-2 p-0.5" role="group" aria-label="The sidebar’s size">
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
                className="pop-round flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
              >
                <Icon d="M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9 4v16" />
              </button>
            </Tooltip>
          </div>
          {/* (Widening, as wide as it will be, so nothing squeezes as it's shown. Narrowing, what
            only shows wide fades out, and the rest moves to the middle with it.) */}
          <div style={{ width: moving && !railed && !ui.rail ? width - 2 * PAD - 1 : undefined }}>
            <Sidebar
              libraryId={active.id}
              frame={frame}
              ui={{ ...ui, rail: railed }}
              setUi={(next) => setUi({ ...next, rail: ui.rail })}
              editing={editing && !ui.rail}
              onDoneEditing={() => setEditing(false)}
            />
          </div>
        </div>
      </aside>
    </div>
  )
}

/** As it narrows, what only shows wide fades out (and, widening, in), and what moves to the
 * middle glides there, as long as the sidebar takes to narrow: when it's narrow, what it shows
 * then is just where it was, so nothing jumps. */
const FADE = 'transition-opacity duration-200 starting:opacity-0 group-data-[narrow]/sb:opacity-0'
// (As long as the sidebar takes to move: GLIDE_MS.)
const GLIDE = 'duration-[600ms] ease-[cubic-bezier(.2,.8,.2,1)] motion-reduce:transition-none'

/** The sidebar's padding (px). */
const PAD = 10

function Sidebar({
  libraryId,
  frame,
  ui,
  setUi,
  editing,
  onDoneEditing,
}: {
  libraryId: number
  frame: HTMLElement | null
  ui: Ui
  setUi: (ui: Ui) => void
  editing: boolean
  onDoneEditing: () => void
}) {
  const navigate = useNavigate()
  const { pins, toggle: togglePin, set: setPins } = usePins()
  const save = useSetPreferences()
  const queryClient = useQueryClient()
  const side = useSidebar()
  const sessions = useSavedSessions(libraryId)
  const playlists = usePlaylists(libraryId)
  const built = (playlists.data ?? []).filter((p) => p.playlist_key !== null)
  const others = useOtherPlaylists(libraryId).data ?? []

  const ours = useRadioStations(libraryId).data ?? []
  const radio = (st: RadioStation): Entry => ({
    id: `radio:${st.id}`,
    title: st.name,
    subtitle: 'Your radio',
    pic: stationPicture(libraryId, st, 120),
    play: () => void startStation(libraryId, { id: st.id, name: st.name, spec: st, rules: st.rules }),
    open: () => navigate(`/play/radios/${st.id}`),
    menu: { kind: 'radio', libraryId, station: st, title: st.name },
  })
  const playlist = (id: number, title: string, thumb: string | null): Entry => {
    const p = built.find((x) => x.id === id)
    const builtKey = p?.playlist_key ?? null
    const play = () =>
      builtKey !== null ? void start(libraryId, { kind: 'playlist', key: builtKey }, title) : showError(`${title} isn’t built yet.`)
    const pic = picture(libraryId, thumb ?? (p ? playlistPicture(libraryId, p) : null))
    return {
      id: `playlist:${id}`,
      title,
      subtitle: 'Playlist',
      pic,
      play,
      open: play,
      menu: { kind: 'playlist', libraryId, id, builtKey, title, thumb: thumb ?? pic },
    }
  }
  // One of the person's other playlists (made by hand, brought over, or imported).
  const otherPlaylist = (key: number, title: string, thumb: string | null): Entry => {
    const p = others.find((x) => x.key === key)
    const play = () => void start(libraryId, { kind: 'playlist', key }, title)
    const pic = picture(libraryId, thumb ?? p?.picture ?? null)
    return {
      id: `playlist:other:${key}`,
      title,
      subtitle: p?.smart ? 'Smart playlist' : 'Playlist',
      pic,
      play,
      open: play,
      menu: { kind: 'playlist', libraryId, id: null, builtKey: key, title, thumb: thumb ?? p?.picture ?? null },
    }
  }
  const pinned = (p: Pin): Entry | null => {
    const key = Number(p.key)
    switch (p.kind) {
      case 'album':
        return {
          id: `album:${p.key}`,
          title: p.title,
          subtitle: p.subtitle,
          pic: picture(libraryId, p.thumb),
          play: () => void start(libraryId, { kind: 'album', key }, p.title),
          open: () => navigate(`/library/albums/${key}`),
          menu: { kind: 'album', libraryId, key, title: p.title, artist: p.subtitle, thumb: p.thumb },
        }
      case 'artist':
        return {
          id: `artist:${p.key}`,
          title: p.title,
          subtitle: 'Artist',
          pic: picture(libraryId, p.thumb),
          round: true,
          play: () => void start(libraryId, { kind: 'artist', key }, p.title),
          open: () => navigate(`/library/artists/${key}`),
          menu: { kind: 'artist', libraryId, key, title: p.title, thumb: p.thumb },
        }
      case 'playlist':
        return p.key.startsWith('other:')
          ? otherPlaylist(Number(p.key.slice(6)), p.title, p.thumb ?? null)
          : playlist(key, p.title, p.thumb ?? null)
      default: {
        // One of your stations (gone, or one of Plex's radios from before: not shown).
        const st = ours.find((x) => `radio:${x.id}` === p.key)
        return st ? radio(st) : null
      }
    }
  }

  const pinnedIds = new Set(pins.map(itemId))
  const hidden = new Set(side.layout.hidden)
  // Pinned, a thing leaves its own section; taken off (a swipe right), it's not shown.
  const keep = (e: Entry | null): e is Entry => e !== null && !pinnedIds.has(e.id) && !hidden.has(e.id)
  // Each with a note in the bar, and Undo there.
  const undoable = (text: string, undo: () => void) =>
    showNote(text, {
      label: 'Undo',
      run: () => {
        hideNote()
        undo()
      },
    })
  const swipes = (e: Entry, inPinned: boolean, inRecent: boolean) => {
    const pin = pinFor(e.menu)
    const flip = pin
      ? (said: string) => {
          togglePin(pin)
          undoable(`${said} “${e.title}”`, () => togglePin(pin))
        }
      : null
    return inPinned
      ? { onRemove: flip ? () => flip('Unpinned') : undefined, removes: 'Unpin' }
      : {
          onRemove: () => undoable(`Took “${e.title}” off the sidebar`, side.takeOff(e.id, inRecent)),
          removes: 'Take it off',
          onPin: flip ? () => flip('Pinned') : undefined,
        }
  }
  // What can be dragged: what's pinned, your radios and the playlists (not Recently played,
  // nor sessions), each within its section, into Pinned, or out to the bottom to take it off.
  const row = (e: Entry, inPinned = false, inRecent = false) => {
    const from: DragList | null = inRecent ? null : inPinned ? 'pinned' : e.menu.kind === 'radio' ? 'radios' : 'playlists'
    const d: Dragged | null = from && { id: e.id, from, title: e.title, pic: e.pic, round: Boolean(e.round) }
    return (
      <Item
        key={e.id}
        entry={e}
        rail={ui.rail}
        {...swipes(e, inPinned, inRecent)}
        drag={
          d && {
            id: e.id,
            grip: drag.grip(d),
            touch: ui.rail ? undefined : drag.touch(d),
            dimmed: drag.dragging === e.id,
            active: drag.active,
            step: (by) => {
              const at = lists[d.from].indexOf(e.id) + by
              if (at >= 0 && at < lists[d.from].length) drop(d, { to: d.from, place: at })
            },
          }
        }
      />
    )
  }
  const radioEntries = ours.map(radio).filter(keep)
  // (In the order they were dragged into, the rest after them.)
  const allPlaylists = inOrder(
    [
      ...built.map((x) => playlist(x.id, x.name, playlistPicture(libraryId, x))),
      ...others.map((x) => otherPlaylist(x.key, x.title, x.picture ?? null)),
    ],
    side.layout.playlists,
  )
  const playlistEntries = allPlaylists.filter(keep)
  // Recently played leaves out what's in the sidebar already (a shown section of radios or
  // playlists), as it does what's pinned: nothing twice.
  const shownIds = new Set(
    side.layout.sections
      .filter((s) => s.shown)
      .flatMap((s) => (s.id === 'radios' ? radioEntries : s.id === 'playlists' ? playlistEntries : []))
      .map((e) => e.id),
  )

  const pinnedEntries = pins.flatMap((p) => {
    const e = pinned(p)
    return e ? [{ ...e, id: itemId(p) }] : []
  })
  const lists: Record<DragList, string[]> = {
    pinned: pinnedEntries.map((e) => e.id),
    radios: radioEntries.map((e) => e.id),
    playlists: playlistEntries.map((e) => e.id),
  }
  const entries = new Map([...pinnedEntries, ...radioEntries, ...playlistEntries].map((e) => [e.id, e]))
  const pinnedShown = side.layout.sections.some((s) => s.id === 'pinned' && s.shown)
  /** `id` moved to `place` in the list (at the end, past it). */
  const placed = (list: string[], id: string, place: number) => {
    const rest = list.filter((x) => x !== id)
    rest.splice(Math.min(place, rest.length), 0, id)
    return rest
  }
  /** Your stations in a new order (those shown: the rest keep their places among them). */
  const orderOurs = (shown: string[]) => {
    const ids = refill(
      ours.map((s) => `radio:${s.id}`),
      shown,
    ).map((id) => Number(id.slice('radio:'.length)))
    const key = radioKeys.stations(libraryId)
    queryClient.setQueryData<RadioStation[]>(key, (old) => (old ? ids.flatMap((id) => old.filter((s) => s.id === id)) : old))
    orderStations(libraryId, ids).catch(() => queryClient.invalidateQueries({ queryKey: key }))
  }
  const drop = (d: Dragged, target: Target) => {
    const e = entries.get(d.id)
    if (!e) return
    if (target.to === 'remove') return swipes(e, d.from === 'pinned', false).onRemove?.()
    if (target.to === 'pin' || target.to === 'pinned') {
      const place = 'place' in target ? target.place : pins.length
      if (d.from === 'pinned') {
        const order = placed(lists.pinned, d.id, place)
        if (order.join() !== lists.pinned.join()) setPins(order.flatMap((id) => pins.filter((p) => itemId(p) === id)))
        return
      }
      const pin = pinFor(e.menu)
      if (!pin) return
      const was = pins
      const next = [...pins]
      next.splice(Math.min(place, next.length), 0, pin)
      while (next.length > MOST_PINS) next.splice(next[0] === pin ? 1 : 0, 1) // (the oldest go)
      // (Pinned shows again, if it was turned off.)
      const sections = side.layout.sections.map((s) => (s.id === 'pinned' ? { ...s, shown: true } : s))
      save.mutate({ play_pins: next, ...(pinnedShown ? {} : { play_sidebar: { ...side.layout, sections } }) })
      return undoable(`Pinned “${e.title}”`, () => setPins(was))
    }
    // Your radios or Playlists: another order there, and out of Pinned if it came from there.
    if (!('place' in target)) return
    const list = lists[target.to]
    const shown = placed(list, d.id, target.place)
    const unpinned = d.from === 'pinned' ? pins.filter((p) => itemId(p) !== d.id) : null
    if (!unpinned && shown.join() === list.join()) return
    const hidden = side.layout.hidden.filter((x) => x !== d.id)
    if (target.to === 'radios') {
      orderOurs(shown)
      if (unpinned) save.mutate({ play_pins: unpinned, play_sidebar: { ...side.layout, hidden } })
      return
    }
    const playlists = refill(
      allPlaylists.map((x) => x.id),
      shown,
    )
    save.mutate({ ...(unpinned ? { play_pins: unpinned } : {}), play_sidebar: { ...side.layout, hidden, playlists } })
  }
  const drag = useSidebarDrag({
    frame,
    pinZone: !(pinnedShown && pinnedEntries.length > 0),
    accepts: (d, to) => {
      const kind = entries.get(d.id)?.menu.kind
      return to === 'pinned' || (to === 'radios' ? kind === 'radio' : kind === 'playlist')
    },
    onDrop: drop,
  })

  const body: Record<SectionId, { items: ReactNode[]; add?: { label: string; to: string } }> = {
    sessions: {
      items: (sessions.data ?? []).map((x) => <SessionRow key={x.id} libraryId={libraryId} saved={x} rail={ui.rail} />),
    },
    pinned: {
      items: pinnedEntries.map((e) => row(e, true)),
    },
    recent: {
      items: side.recent
        .map((p) => {
          const e = pinned(p)
          return e && { ...e, id: itemId(p) }
        })
        .filter(keep)
        .filter((e) => !shownIds.has(e.id))
        .map((e) => row(e, false, true)),
    },
    radios: {
      items: radioEntries.map((e) => row(e)),
      add: { label: 'A new radio', to: '/play/radios/new' },
    },
    playlists: {
      items: playlistEntries.map((e) => row(e)),
      add: { label: 'A new playlist', to: '/library/playlists/new' },
    },
  }

  const section = (s: Section) => {
    const { items, add } = body[s.id]
    // (A section with nothing in it is left out.)
    if (!items.length) return null
    const title = SECTION_NAMES[s.id]
    const shut = Boolean(ui.shut[s.id])
    const shown = s.count ? items.slice(0, s.count) : items
    return (
      <section
        key={s.id}
        aria-label={title}
        data-drop-list={s.id === 'pinned' || s.id === 'radios' || s.id === 'playlists' ? s.id : undefined}
        data-shut={shut ? '' : undefined}
      >
        {/* (The same height wide and narrow; narrowing, the line between sections fades in, and
            the arrow glides to the middle.) */}
        <div className="pop-divide relative mt-2.5 flex h-7 items-center before:absolute before:inset-x-1 before:-top-1 before:border-t before:border-border before:opacity-0 before:transition-opacity before:duration-300 group-data-[narrow]/sb:before:opacity-100">
          <Tooltip content={ui.rail ? title : null} className="min-w-0 flex-1">
            <button
              type="button"
              aria-expanded={!shut}
              aria-label={ui.rail ? title : undefined}
              onClick={() => setUi({ ...ui, shut: { ...ui.shut, [s.id]: !shut } })}
              className={`flex h-7 w-full min-w-0 items-center gap-1 rounded-md px-1.5 text-xs font-semibold text-muted hover:text-text ${add && !ui.rail ? 'pr-7' : ''} ${GLIDE} transition-[padding] group-data-[narrow]/sb:pl-[var(--sb-rail-arrow)]`}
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
        {!shut && <div className="grid gap-px">{shown}</div>}
      </section>
    )
  }

  return (
    <>
      {editing && <SidebarEditor layout={side.layout} onChange={side.setSections} onPutBack={side.putBack} onDone={onDoneEditing} />}
      {side.layout.sections.filter((s) => s.shown).map(section)}
      {drag.overlay}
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
      <p className="px-1 pb-1.5 text-xs font-semibold text-muted">The sidebar</p>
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
      <p className="mt-2 px-1 text-xs text-muted">Swipe an item right to remove it, or left to pin it.</p>
      <div className="mt-2 flex items-center justify-between gap-2 px-1">
        {layout.hidden.length > 0 ? (
          <button type="button" onClick={onPutBack} className="text-xs text-accent hover:underline">
            Put back the {layout.hidden.length} taken off
          </button>
        ) : (
          <span />
        )}
        <Button variant="primary" size="xs" round onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  )
}

/** A pin's picture: the library's (an album, an artist) or one of ours (a playlist's image). */
function picture(libraryId: number, thumb: string | null | undefined): string | null {
  if (!thumb) return null
  return thumb.startsWith('/api/') ? thumb : imageUrl(libraryId, thumb, 80)
}

/** A playlist's picture: its own image, else its first album cover (as the library has it). */
function playlistPicture(libraryId: number, p: Playlist): string | null {
  if (p.art?.applied) return `/api/libraries/${libraryId}/playlists/${p.id}/image?v=${p.art.applied}`
  const covers = (p.last_result as { covers?: string[] }).covers ?? []
  return covers[0] ?? null
}

/** Behind a row swiped: taking it off, unpinning it, pinning it. */
const TAKE_OFF = 'M6 6l12 12M18 6 6 18'
// (The pin as the queue's and Info's have it, PinIcon.)
const UNPIN = 'M12 16v6M8 3h8l-1 6 3 4H6l3-4zM3 3l18 18'
const PIN = 'M12 16v6M8 3h8l-1 6 3 4H6l3-4z'

function Item({
  entry: e,
  rail,
  onRemove,
  removes = 'Take it off',
  onPin,
  drag,
}: {
  entry: Entry
  rail: boolean
  onRemove?: () => void
  removes?: string
  onPin?: () => void
  /** Where it can be dragged about the sidebar (see sidebarDrag): the mouse's drag up or down,
   * a finger's hold, and Alt + ↑ / ↓. */
  drag?: {
    id: string
    grip: Upright
    touch?: (e: ReactTouchEvent) => void
    dimmed: boolean
    active: () => boolean
    step: (by: -1 | 1) => void
  } | null
}) {
  const menu = useMenuOpeners(e.menu)
  const player = usePlayer()
  // A swipe (a finger, the mouse held down and dragged, a trackpad): right takes it off, left
  // pins it (swipeAway).
  const swipes = Boolean(onRemove || onPin) && !rail
  // (Narrowed, it isn't swiped, but it's still dragged up or down.)
  const swipe = useSwipeAway<HTMLDivElement, HTMLDivElement>(swipes ? { right: onRemove, left: onPin } : {}, {
    enabled: swipes || Boolean(drag),
    upright: drag?.grip ?? null,
    list: 'sidebar',
  })
  // (The click that ends a swipe isn't one.)
  // What a click on it does, for the pointer: a playlist or a radio plays (it has no
  // page of its own here); an album, an artist or your station opens its page.
  const clicks = e.open === e.play ? 'play' : 'open'
  const click = (ev: ReactMouseEvent, then: () => void) => {
    if (swipe.swiped()) return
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
  // Narrowed, there's only the picture: a station or a playlist plays from it (its page is a
  // click away in its menu), and an album or an artist opens. (The same row, wide or narrow, so
  // its picture isn't drawn again as the sidebar settles.)
  const railPlays = e.menu.kind === 'radio' || e.menu.kind === 'playlist'
  const dx = swipe.offset
  return (
    <div
      ref={swipe.slot}
      style={swipe.slotStyle}
      data-drag-row={drag?.id}
      className={`relative overflow-hidden transition-opacity ${drag?.dimmed ? 'opacity-30' : ''} ${rail ? '' : 'pop-swipe rounded-lg'}`}
    >
      {/* (Behind it as it's swiped: one colour each way, and its icon.) */}
      {dx !== 0 && (
        <span
          aria-hidden
          className={`absolute inset-0 flex items-center rounded-lg px-3 ${dx > 0 ? 'justify-start bg-danger/90 text-white' : 'justify-end bg-accent/85 text-bg'}`}
        >
          <Icon d={dx > 0 ? (removes === 'Unpin' ? UNPIN : TAKE_OFF) : PIN} className="size-[18px]" />
        </span>
      )}
      <div
        ref={swipe.ref}
        {...swipe.handlers}
        data-testid={swipes ? 'swipe-row' : undefined}
        // (Not the browser's own drag of its picture.)
        onDragStart={(ev) => ev.preventDefault()}
        data-playing={playing || undefined}
        className={
          rail
            ? 'flex h-[var(--sb-row,56px)] items-center justify-center'
            : `pop-row group relative flex h-[var(--sb-row,44px)] min-w-0 touch-pan-y items-center gap-2.5 rounded-lg px-1.5 hover:bg-surface-2/70 hover:pr-10 has-[:focus-visible]:pr-10 group-data-[narrow]/sb:!pr-1.5 ${dx === 0 ? '' : 'bg-bg'}`
        }
        style={swipe.rowStyle}
        // (Its own pointer handlers swipe it: only the right click here. Not while it's
        // dragged: a long press on Android is one too.)
        onContextMenu={rail ? undefined : (ev) => (drag?.active() ? ev.preventDefault() : menu.props.onContextMenu(ev))}
        onTouchStart={drag?.touch}
        onKeyDown={(ev) => {
          if (!drag || !ev.altKey || (ev.key !== 'ArrowUp' && ev.key !== 'ArrowDown')) return
          ev.preventDefault()
          drag.step(ev.key === 'ArrowUp' ? -1 : 1)
        }}
      >
        <Tooltip content={rail ? e.title : null} className="shrink-0">
          <span className="relative">
            {pic}
            {rail ? (
              <button
                type="button"
                aria-label={e.title}
                {...menu.props}
                onClick={(ev) => swipe.swiped() || menu.tapped(ev) || (railPlays ? e.play() : e.open())}
                data-click={railPlays ? 'play' : clicks}
                className={`absolute inset-0 ${shape}`}
              />
            ) : (
              !menu.twoTap && (
                <button
                  type="button"
                  aria-label={`Play ${e.title}`}
                  onClick={(ev) => click(ev, e.play)}
                  data-click="play"
                  className={`absolute inset-0 flex items-center justify-center bg-black/50 text-white opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 ${shape}`}
                >
                  <svg viewBox="0 0 12 12" className="ml-0.5 size-3" aria-hidden>
                    <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
                  </svg>
                </button>
              )
            )}
          </span>
        </Tooltip>
        {!rail && (
          <>
            <button type="button" onClick={(ev) => click(ev, e.open)} data-click={clicks} className={`min-w-0 flex-1 text-left ${FADE}`}>
              <span className={`block truncate text-[length:var(--sb-title,13px)] font-medium ${playing ? 'text-accent' : ''}`}>
                {e.title}
              </span>
              {e.subtitle && <span className="block truncate text-[length:var(--sb-sub,11.5px)] text-muted">{e.subtitle}</span>}
            </button>
            {playing && (
              <span className={FADE}>
                <Bars moving={player.status === 'playing'} />
              </span>
            )}
            {/* (Over the row's end, which makes room for it: a name has the whole row otherwise.) */}
            <span className="absolute right-1.5 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100 group-data-[narrow]/sb:!opacity-0">
              <MoreButton target={e.menu} className="size-7" />
            </span>
          </>
        )}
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
function SessionRow({ libraryId, saved, rail }: { libraryId: number; saved: SavedSession; rail: boolean }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [song, ...next] = saved.songs
  const refresh = () => qc.invalidateQueries({ queryKey: sessionKeys.all(libraryId) })
  const resume = async () => {
    setBusy(true)
    try {
      await resumeSaved(libraryId, saved)
    } catch (error) {
      showError(errorMessage(error))
    } finally {
      setBusy(false)
      void refresh()
    }
  }
  const forget = async () => {
    try {
      await deleteSession(libraryId, saved.id)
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
