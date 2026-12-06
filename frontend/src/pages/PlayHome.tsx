import { useQuery } from '@tanstack/react-query'
import {
  Children,
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react'
import { Link } from 'react-router'
import { StationTile } from '../components/RadioStations'
import { useRadioStations } from '../api/radio'
import { api, errorMessage, unwrap } from '../api/client'
import { useMe, useSetPreferences } from '../api/hooks'
import { imageUrl } from '../api/library'
import { useRediscover, useStatsOverview } from '../api/stats'
import { MoreButton } from '../components/QuickMenu'
import { Tooltip } from '../components/Tooltip'
import { Dialog } from '../components/Dialog'
import { GigRow } from '../components/GigRow'
import { Button, Notice, Spinner } from '../components/ui'
import { useLiveSettings, useLiveShows } from '../api/live'
import { HeardSoFar } from '../components/HeardSoFar'
import { NewsList, NewsSources } from '../components/News'
import { ScrobbledMissing } from '../components/ScrobbledMissing'
import { isOver } from '../live'
import { useLibraryServer } from '../components/useLibraryServer'
import { showError, showNote, start, usePlayer } from '../player/engine'
import { fetchMixTracks, usePlexMixes, type PlexMix } from '../api/player'
import { menuProps, useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { AlbumTile, RADIO_COLOURS, RadioTile, usePlexStations } from './PlayPages'
import { shownWidgets, STANDARD } from '../player/home'
import { TodayCharts, TodayMore, TodayNumberOnes, TodayPeople, TodayReleases } from '../components/TodayInMusic'
import { RoomOf, useRoom, useSideways, useWide, type Room } from '../components/widgetRoom'

/**
 * Play mode's home: widgets, as in Plexamp (and the Play mockup). Each person has their own,
 * edited on the page: the pencil, then add a widget (at the top), drag one by its handle,
 * size it by its corner (a third, a half or the whole width; one to three rows high), hide it
 * (the red ✕); Done, or Reset (asked first). Each in its own card, side by side as they fit.
 * Saved to the account.
 */

/** A widget's size: how wide its card is (in sixths of the page: a third, a half, two thirds,
 * the whole) and how high (in rows: that many rows of tiles with their titles, or a list as
 * tall). (Where there isn't room, they go to the whole width, then a third and two thirds to
 * half.) */
export type Box = { w: 2 | 3 | 4 | 6; h: 1 | 2 | 3 }
/** The old sizes (S, M, L), as boxes. */
export type Size = 's' | 'm' | 'l'
const OF_SIZE: Record<Size, Box> = { s: { w: 2, h: 1 }, m: { w: 3, h: 1 }, l: { w: 6, h: 1 } }
const SIZE_OF: Record<Box['w'], Size> = { 2: 's', 3: 'm', 4: 'm', 6: 'l' }
const WIDTHS: Box['w'][] = [2, 3, 4, 6]
const WIDTH_NAMES: Record<Box['w'], string> = { 2: 'a third', 3: 'half', 4: 'two thirds', 6: 'the whole width' }
/** `fills`: a list, as many lines as fit its card (the rows give its height); else tiles, the
 * rows giving how many rows of them. `settings`: its own settings, behind a cog on its card
 * (shown while editing the page). */
/** `to`: where its title goes (a page with more of the same). */
type Widget = {
  name: string
  about: string
  size: Size
  fills?: boolean
  to?: string
  body: (serverId: number) => ReactNode
  settings?: () => ReactNode
}
const SizeOf = createContext<Size>('m')
/** A widget's rows (its height). */
const RowsOf = createContext<Box['h']>(1)
const useRows = () => useContext(RowsOf)
/** Each card's width in the page's six columns (measured against the space the page has, which
 * the panels beside it take from). */
const SPAN: Record<Box['w'], string> = {
  2: 'col-span-6 @2xl:col-span-3 @5xl:col-span-2',
  3: 'col-span-6 @2xl:col-span-3',
  4: 'col-span-6 @2xl:col-span-3 @5xl:col-span-4',
  6: 'col-span-6',
}
/** A list's row (px): about a tile with its two lines of text; and the cards' gap. */
const ROW_H = 196
const CARD_GAP = 20
/** At most this many tiles in a widget (it scrolls sideways to the rest). */
const MOST_TILES = 50
/** A cover's least width in a row (px), and the gap between them. */
const TILE_MIN = 132
const TILE_GAP = 16
/** A cover's least width where tiles scroll down (a third of the page): two to a row, three on a
 * very wide screen. */
const TILE_DOWN = 180
/** A gig's row in a list (about, px). */
const GIG_H = 100
/** Under a tile's picture: its title and subtitle (px). */
const TEXT_H = 48

const WIDGETS: Record<string, Widget> = {
  played: { name: 'Recently played', size: 'l', about: 'The albums you played lately', body: (id) => <RecentlyPlayed serverId={id} /> },
  radios: {
    name: 'Your radios',
    size: 'l',
    about: "Your stations, and Plex's radios for your library",
    body: (id) => <Radios serverId={id} />,
  },
  // (Its title: every track by how often it was played these 30 days.)
  repeat: {
    name: 'On repeat',
    size: 'm',
    fills: true,
    to: '/play/tracks?sort=recent',
    about: 'The tracks you keep coming back to (30 days)',
    body: (id) => <OnRepeat serverId={id} />,
  },
  artists: {
    name: "Artists you're into",
    size: 'l',
    about: "Who you've played most this month",
    body: (id) => <TopArtists serverId={id} />,
  },
  albums: {
    name: 'Albums in rotation',
    size: 'l',
    about: 'The albums you played most this month',
    body: (id) => <TopAlbums serverId={id} />,
  },
  rediscover: {
    name: 'Rediscover',
    size: 'm',
    fills: true,
    to: '/play/rediscover',
    about: "Tracks you loved and haven't played for a while",
    body: (id) => <Rediscover serverId={id} />,
  },
  mixes: {
    name: 'Mixes for you',
    size: 'l',
    about: "Plex's own mixes for your library, as in Plexamp",
    body: (id) => <PlexMixes serverId={id} />,
  },
  added: { name: 'Recently added', size: 'l', about: 'New in your library', body: (id) => <RecentlyAdded serverId={id} /> },
  yearago: { name: 'A year ago', size: 'm', about: 'What you played this week last year', body: (id) => <YearAgo serverId={id} /> },
  heard: { name: 'Heard so far', size: 's', about: "How much of your library you've played", body: (id) => <HeardSoFar serverId={id} /> },
  islands: {
    name: 'Islands',
    size: 'l',
    about: 'Your artists with the fewest similar artists in your library',
    body: (id) => <ArtistLinks serverId={id} order="islands" />,
  },
  hubs: {
    name: 'Hubs',
    size: 'l',
    about: 'Your artists with the most similar artists in your library',
    body: (id) => <ArtistLinks serverId={id} order="hubs" />,
  },
  missing: {
    name: 'Not in your library',
    size: 'm',
    fills: true,
    about: "The artists you've scrobbled most that your library doesn't have",
    body: (id) => <MissingArtists serverId={id} />,
  },
  news: {
    name: 'Music news',
    size: 'm',
    fills: true,
    about: 'The latest music news, stories about your artists first',
    body: (id) => <NewsList serverId={id} />,
    settings: () => <NewsSources />,
  },
  artistnews: {
    name: 'News feed',
    size: 'm',
    fills: true,
    about: 'Music news about artists in your library',
    body: (id) => <NewsList serverId={id} artists />,
    settings: () => <NewsSources />,
  },
  gigs: {
    name: 'Gigs coming up',
    size: 'm',
    fills: true,
    about: 'Gigs near you by the artists you listen to (from Explore)',
    body: (id) => <Gigs serverId={id} />,
  },
  todayreleases: {
    name: 'Released on this day',
    size: 'm',
    fills: true,
    about: 'Albums in your library that came out on this day, newest first',
    body: (id) => <TodayReleases serverId={id} />,
  },
  todaypeople: {
    name: 'Births and deaths',
    size: 'm',
    fills: true,
    about: 'Your artists born, formed, split up or died on this day, newest first',
    body: (id) => <TodayPeople serverId={id} />,
  },
  todaynumberones: {
    name: 'Number ones on this day',
    size: 'm',
    fills: true,
    about: "The charts' number ones 10, 20, 30… years ago, linked to your library where they're in it",
    body: (id) => <TodayNumberOnes serverId={id} />,
    settings: () => <TodayCharts />,
  },
  todaymore: {
    name: 'On this day in music',
    size: 'm',
    fills: true,
    about: 'What happened in music on this day, and films about music out on it, newest first',
    body: (id) => <TodayMore serverId={id} />,
  },
}

export function PlayHomePage() {
  const { active, blocker } = useLibraryServer()
  const me = useMe()
  const save = useSetPreferences()
  const [editing, setEditing] = useState(false)
  const [order, setOrder] = useState<string[] | null>(null) // (while editing)
  const [sized, setSized] = useState<Record<string, Box> | null>(null) // (while editing)
  const [resetting, setResetting] = useState(false)
  // What the page was when editing began (as saved), for Cancel; and whether it's changed.
  const before = useRef<{ play_home: string[] | null; play_home_sizes: Record<string, Size>; play_home_boxes: Record<string, Box> } | null>(
    null,
  )
  const [changed, setChanged] = useState(false)
  if (blocker) return blocker
  const serverId = active!.id
  const saved = shownWidgets(me.data?.preferences?.play_home, Object.keys(WIDGETS))
  const shown = order ?? saved
  const savedBoxes = (): Record<string, Box> => ({
    // (Sized before boxes: S, M and L, one row high.)
    ...Object.fromEntries(Object.entries(me.data?.preferences?.play_home_sizes ?? {}).map(([id, s]) => [id, OF_SIZE[s]])),
    ...me.data?.preferences?.play_home_boxes,
  })
  const boxes: Record<string, Box> = {
    ...Object.fromEntries(Object.entries(WIDGETS).map(([id, w]) => [id, OF_SIZE[w.size]])),
    ...(sized ?? savedBoxes()),
  }
  const put = (next: string[]) => {
    setOrder(next)
    setChanged(true)
    save.mutate({ play_home: next })
  }
  const resize = (id: string, box: Box) => {
    const next = { ...(sized ?? savedBoxes()), [id]: box }
    setSized(next)
    setChanged(true)
    save.mutate({ play_home_boxes: next })
  }
  const stop = () => {
    setEditing(false)
    setOrder(null)
    setSized(null)
    setChanged(false)
  }
  // Cancel: back to how it was (saved again, when anything changed).
  const cancel = () => {
    if (changed && before.current) save.mutate(before.current)
    stop()
  }
  return (
    <div>
      <div className="mb-6 flex items-center justify-between gap-3">
        <h1 className="font-display text-3xl font-bold tracking-tight">Home</h1>
        {editing ? (
          <div className="flex items-center gap-2">
            <Tooltip content="Back to the standard widgets, at their standard sizes">
              <button
                type="button"
                onClick={() => setResetting(true)}
                className="rounded-full px-3 py-1.5 text-sm text-muted hover:text-text"
              >
                Reset
              </button>
            </Tooltip>
            <Tooltip content="Put it back as it was (Esc)">
              <button type="button" onClick={cancel} className="rounded-full px-3 py-1.5 text-sm text-muted hover:text-text">
                Cancel
              </button>
            </Tooltip>
            <button
              type="button"
              onClick={stop}
              className="rounded-full bg-accent px-4 py-1.5 text-sm font-semibold text-on-accent hover:bg-accent-strong"
            >
              Done
            </button>
          </div>
        ) : (
          <Tooltip content="Change what's here">
            <button
              type="button"
              aria-label="Change what's here"
              onClick={() => {
                const p = me.data?.preferences
                before.current = {
                  play_home: p?.play_home ?? null,
                  play_home_sizes: p?.play_home_sizes ?? {},
                  play_home_boxes: p?.play_home_boxes ?? {},
                }
                setOrder(saved)
                setSized(savedBoxes())
                setEditing(true)
              }}
              className="flex size-9 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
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
                <path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
              </svg>
            </button>
          </Tooltip>
        )}
      </div>
      {/* (Added at the top, where it's seen.) */}
      {editing && <AddWidget hidden={Object.keys(WIDGETS).filter((id) => !shown.includes(id))} onAdd={(id) => put([id, ...shown])} />}
      <WidgetList serverId={serverId} shown={shown} boxes={boxes} editing={editing} onChange={put} onResize={resize} onCancel={cancel} />
      {resetting && (
        <Dialog title="Reset your home?" onClose={() => setResetting(false)} panelClassName="w-full max-w-md">
          <div className="space-y-4 text-sm">
            <p>Your widgets go back to the standard set, in the standard order and sizes.</p>
            <div className="flex gap-2">
              <Button
                onClick={() => {
                  setOrder(STANDARD)
                  setSized({})
                  setChanged(true)
                  save.mutate({ play_home: null, play_home_sizes: {}, play_home_boxes: {} })
                  setResetting(false)
                }}
              >
                Reset
              </Button>
              <Button variant="secondary" onClick={() => setResetting(false)}>
                Keep mine
              </Button>
            </div>
          </div>
        </Dialog>
      )}
      {!editing && shown.length === 0 && <p className="text-sm text-muted">Nothing here: the pencil adds widgets.</p>}
    </div>
  )
}

/** The widgets, in order, side by side as their sizes fit; while editing, each one dragged by
 * its handle (the others making room). */
function WidgetList({
  serverId,
  shown,
  boxes,
  editing,
  onChange,
  onResize,
  onCancel,
}: {
  serverId: number
  shown: string[]
  boxes: Record<string, Box>
  editing: boolean
  onChange: (next: string[]) => void
  onResize: (id: string, box: Box) => void
  /** Esc while editing (not while a dialog or a list of choices is open: Esc closes that). */
  onCancel: () => void
}) {
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!editing) return
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || e.defaultPrevented || document.querySelector('[role="dialog"], [role="listbox"]')) return
      onCancel()
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [editing, onCancel])
  const [drag, setDrag] = useState<{ id: string; dx: number; dy: number } | null>(null)
  const before = useRef(new Map<string, { x: number; y: number }>())

  // The others slide to their new places (FLIP: where they were, to where they are).
  useLayoutEffect(() => {
    const el = list.current
    if (!el) return
    for (const child of el.children as HTMLCollectionOf<HTMLElement>) {
      const id = child.dataset.widget!
      const was = before.current.get(id)
      const now = child.getBoundingClientRect()
      if (was && (Math.abs(was.x - now.left) > 1 || Math.abs(was.y - now.top) > 1) && id !== drag?.id) {
        child.animate?.([{ transform: `translate(${was.x - now.left}px, ${was.y - now.top}px)` }, { transform: 'none' }], {
          duration: 240,
          easing: 'cubic-bezier(.2,.8,.2,1)',
        })
      }
    }
    before.current = new Map()
  }, [shown, boxes, drag?.id])
  const remember = () => {
    const map = new Map<string, { x: number; y: number }>()
    for (const child of (list.current?.children ?? []) as HTMLCollectionOf<HTMLElement>) {
      const r = child.getBoundingClientRect()
      map.set(child.dataset.widget!, { x: r.left, y: r.top })
    }
    before.current = map
  }

  const grab = (id: string, e: ReactPointerEvent) => {
    e.preventDefault()
    const el = list.current
    if (!el) return
    const grabbed = (el.children[shown.indexOf(id)] as HTMLElement).getBoundingClientRect()
    // (Where on the card it was taken hold of: it stays under the pointer there.)
    const hold = { x: e.clientX - grabbed.left, y: e.clientY - grabbed.top }
    let order = [...shown]
    // The one it just changed places with, until the pointer's off it (a small card and a large
    // one would otherwise keep changing back).
    let passed: string | null = null
    setDrag({ id, dx: 0, dy: 0 })
    const move = (ev: PointerEvent) => {
      const children = [...el.children] as HTMLElement[]
      const at = order.indexOf(id)
      const me = children[at]
      // Over another card: it takes that one's place.
      let to = at
      children.forEach((c, i) => {
        if (i === at) return
        const b = c.getBoundingClientRect()
        const over = ev.clientX >= b.left && ev.clientX <= b.right && ev.clientY >= b.top && ev.clientY <= b.bottom
        if (c.dataset.widget === passed) {
          if (!over) passed = null
        } else if (over) to = i
      })
      if (to !== at) {
        remember()
        passed = order[to]
        order = [...order]
        order.splice(at, 1)
        order.splice(to, 0, id)
        onChange(order)
      }
      // (From where it lies in the grid, offsetLeft/Top: its own lift isn't counted.)
      const area = el.getBoundingClientRect()
      setDrag({ id, dx: ev.clientX - hold.x - (area.left + me.offsetLeft), dy: ev.clientY - hold.y - (area.top + me.offsetTop) })
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      setDrag(null)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  // Its size, by its corner: the width snaps to a third, a half or the whole, the height to
  // one to three rows; an outline shows where it'll snap while it's dragged.
  const [sizing, setSizing] = useState<{ id: string; box: Box; width: number; height: number } | null>(null)
  // A row's height in this card (its body's, by its rows): a row of tiles is as tall as the
  // tiles are wide.
  const rowOf = (card: HTMLElement, was: Box) => {
    const body = card.querySelector<HTMLElement>('[data-body]')
    return body ? (body.offsetHeight + TILE_GAP) / was.h : ROW_H + TILE_GAP
  }
  const outline = (card: HTMLElement, box: Box, was: Box) => {
    const all = list.current!.clientWidth
    const col = (all - 5 * CARD_GAP) / 6
    // (Where there isn't room for a third or a half, it's the whole width anyway.)
    const shown = card.offsetWidth >= all - 1 && was.w !== 6 ? all : box.w * col + (box.w - 1) * CARD_GAP
    return { width: Math.min(all, shown), height: card.offsetHeight + (box.h - was.h) * rowOf(card, was) }
  }
  const grabCorner = (id: string, e: ReactPointerEvent<HTMLElement>) => {
    if (e.button !== 0) return
    e.preventDefault()
    const card = e.currentTarget.closest('section') as HTMLElement
    const was = boxes[id] ?? OF_SIZE[WIDGETS[id].size]
    const area = list.current!.getBoundingClientRect()
    const top = card.getBoundingClientRect()
    const col = (area.width - 5 * CARD_GAP) / 6
    let box = was
    setSizing({ id, box, ...outline(card, box, was) })
    const move = (ev: PointerEvent) => {
      const across = (ev.clientX - top.left + CARD_GAP / 2) / (col + CARD_GAP)
      const w = WIDTHS.reduce((a, b) => (Math.abs(b - across) < Math.abs(a - across) ? b : a))
      const rows = was.h + (ev.clientY - top.bottom) / rowOf(card, was)
      const h = Math.min(3, Math.max(1, Math.round(rows))) as Box['h']
      box = { w, h }
      setSizing({ id, box, ...outline(card, box, was) })
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      setSizing(null)
      if (box.w !== was.w || box.h !== was.h) {
        remember()
        onResize(id, box)
      }
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }
  const sizeBy = (id: string, key: string): boolean => {
    const was = boxes[id] ?? OF_SIZE[WIDGETS[id].size]
    const i = WIDTHS.indexOf(was.w)
    const next: Box =
      key === 'ArrowRight' ? { ...was, w: WIDTHS[Math.min(WIDTHS.length - 1, i + 1)] }
      : key === 'ArrowLeft' ? { ...was, w: WIDTHS[Math.max(0, i - 1)] }
      : key === 'ArrowDown' ? { ...was, h: Math.min(3, was.h + 1) as Box['h'] }
      : key === 'ArrowUp' ? { ...was, h: Math.max(1, was.h - 1) as Box['h'] }
      : was // prettier-ignore
    if (next === was) return false
    if (next.w !== was.w || next.h !== was.h) {
      remember()
      onResize(id, next)
    }
    return true
  }

  const moveBy = (id: string, step: -1 | 1) => {
    const at = shown.indexOf(id)
    const to = at + step
    if (to < 0 || to >= shown.length) return
    remember()
    const next = [...shown]
    next.splice(at, 1)
    next.splice(to, 0, id)
    onChange(next)
  }

  return (
    <div ref={list} className="relative grid grid-cols-6 items-stretch @container" style={{ gap: CARD_GAP }}>
      {shown.map((id) => {
        const w = WIDGETS[id]
        const lifted = drag?.id === id
        const box = boxes[id] ?? OF_SIZE[w.size]
        const size = SIZE_OF[box.w]
        return (
          <section
            key={id}
            data-widget={id}
            aria-label={w.name}
            // Each in its own card (the page was flat without them); dashed while editing.
            data-size={size}
            data-rows={box.h}
            className={`pop-card relative flex min-w-0 flex-col rounded-2xl border bg-surface p-4 sm:p-5 ${SPAN[box.w]} ${editing ? 'border-dashed border-border' : 'border-border'} ${lifted ? 'z-10 border-solid border-accent shadow-2xl' : ''}`}
            // As many of the grid's rows as it's tall, so a tall one can have two (or three) beside
            // it, one above the other; the rows are as tall as what's in them.
            style={{ gridRow: `span ${box.h}`, ...(lifted ? { transform: `translate(${drag.dx}px, ${drag.dy}px)` } : {}) }}
          >
            <div className="relative mb-3 flex items-center gap-2">
              {editing && (
                <Tooltip content="Drag to move (or the arrow keys)">
                  <button
                    type="button"
                    aria-label={`Move ${w.name}`}
                    onPointerDown={(e) => grab(id, e)}
                    onKeyDown={(e) => {
                      if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') moveBy(id, -1)
                      if (e.key === 'ArrowDown' || e.key === 'ArrowRight') moveBy(id, 1)
                    }}
                    className="flex size-7 cursor-grab touch-none items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text active:cursor-grabbing"
                  >
                    <svg viewBox="0 0 24 24" className="size-4" fill="currentColor" aria-hidden>
                      {[6, 12, 18].flatMap((y) => [9, 15].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.6" />))}
                    </svg>
                  </button>
                </Tooltip>
              )}
              <h2 className="min-w-0 truncate font-display text-xl font-bold tracking-tight">
                {w.to && !editing ? (
                  <Link to={w.to} data-click="open" className="hover:underline">
                    {w.name}
                  </Link>
                ) : (
                  w.name
                )}
              </h2>
              {/* (Its settings are part of arranging the page: the cog shows while editing.) */}
              {w.settings && editing && <WidgetSettings name={w.name}>{w.settings()}</WidgetSettings>}
            </div>
            <Measured
              className={`@container flex-1 ${editing ? 'pointer-events-none opacity-80' : ''}`}
              fills={w.fills ? box.h * ROW_H + (box.h - 1) * TILE_GAP : null}
            >
              <SizeOf.Provider value={size}>
                <RowsOf.Provider value={box.h}>{w.body(serverId)}</RowsOf.Provider>
              </SizeOf.Provider>
            </Measured>
            {editing && (
              <>
                {/* Hide it: a red ✕ on its corner. */}
                <Tooltip content={`Hide ${w.name}`} className="absolute -right-2.5 -top-2.5 z-[2]">
                  <button
                    type="button"
                    aria-label={`Hide ${w.name}`}
                    onClick={() => onChange(shown.filter((x) => x !== id))}
                    className="flex size-6 items-center justify-center rounded-full bg-danger text-white shadow-md transition-transform hover:scale-110"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      className="size-3.5"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={3}
                      strokeLinecap="round"
                      aria-hidden
                    >
                      <path d="M6 6l12 12M18 6 6 18" />
                    </svg>
                  </button>
                </Tooltip>
                {/* Its size: drag the corner (or the arrow keys on it). */}
                <Tooltip content="Drag to size it (or the arrow keys)" className="absolute bottom-1 right-1 z-[2]">
                  <button
                    type="button"
                    aria-label={`Size ${w.name}: ${WIDTH_NAMES[box.w]}, ${box.h} ${box.h === 1 ? 'row' : 'rows'}`}
                    onPointerDown={(e) => grabCorner(id, e)}
                    onKeyDown={(e) => sizeBy(id, e.key) && e.preventDefault()}
                    className="flex size-7 cursor-nwse-resize touch-none items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      className="size-4"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={2}
                      strokeLinecap="round"
                      aria-hidden
                    >
                      <path d="M20 10 10 20M20 15l-5 5M20 4 4 20" />
                    </svg>
                  </button>
                </Tooltip>
                {sizing?.id === id && (
                  <div
                    aria-hidden
                    className="pointer-events-none absolute left-[-1px] top-[-1px] z-[3] rounded-2xl border-2 border-dashed border-accent bg-accent/5 transition-[width,height] duration-150"
                    style={{ width: sizing.width, height: sizing.height }}
                  />
                )}
              </>
            )}
          </section>
        )
      })}
    </div>
  )
}

/** A widget's own settings: a cog at the right of its title, opening them in a panel under it
 * (closed by a click elsewhere, or Esc). */
function WidgetSettings({ name, children }: { name: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', esc)
    }
  }, [open])
  return (
    <div ref={box} className="ml-auto">
      <Tooltip content={`${name}: settings`}>
        <button
          type="button"
          aria-label={`${name}: settings`}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className={`flex size-8 items-center justify-center rounded-md hover:bg-surface-2 hover:text-text ${open ? 'bg-surface-2 text-text' : 'text-muted'}`}
        >
          <svg
            viewBox="0 0 24 24"
            className="size-[18px]"
            fill="none"
            stroke="currentColor"
            strokeWidth={1.8}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <circle cx="12" cy="12" r="3" />
            <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
          </svg>
        </button>
      </Tooltip>
      {open && (
        <div
          role="dialog"
          aria-label={`${name}: settings`}
          className="absolute right-0 top-full z-30 mt-1 w-72 rounded-xl border border-border bg-surface p-4 shadow-xl"
        >
          {children}
        </div>
      )}
    </div>
  )
}

function AddWidget({ hidden, onAdd }: { hidden: string[]; onAdd: (id: string) => void }) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const menu = useRef<HTMLUListElement>(null)
  // Below the button if it fits above the player bar (or the window's edge), else above it; and
  // no taller than the room there.
  useLayoutEffect(() => {
    const el = menu.current
    const button = box.current?.getBoundingClientRect()
    if (!open || !el || !button) return
    const bar = document.querySelector('section[aria-label="Now playing"]')?.getBoundingClientRect()
    const floor = Math.min(window.innerHeight, bar && bar.height > 0 ? bar.top : window.innerHeight) - 8
    const below = floor - button.bottom - 8
    const above = button.top - 72 // (under the header)
    const up = el.scrollHeight > below && above > below
    el.style.top = up ? 'auto' : '100%'
    el.style.bottom = up ? '100%' : 'auto'
    el.style.marginTop = up ? '0' : '8px'
    el.style.marginBottom = up ? '8px' : '0'
    el.style.maxHeight = `${Math.max(160, up ? above : below)}px`
    el.style.visibility = 'visible'
  }, [open])
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && setOpen(false)
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [open])
  if (!hidden.length) return null
  return (
    <div ref={box} className="relative mb-5">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-border py-4 text-sm font-medium text-muted hover:border-muted hover:text-text"
      >
        <span aria-hidden>+</span> Add a widget
      </button>
      {open && (
        <ul
          ref={menu}
          role="menu"
          style={{ visibility: 'hidden' }}
          className="absolute left-1/2 z-20 w-80 -translate-x-1/2 overflow-y-auto rounded-xl border border-border bg-surface p-1.5 shadow-2xl"
        >
          {hidden.map((id) => (
            <li key={id}>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  onAdd(id)
                  setOpen(false)
                }}
                className="block w-full rounded-lg px-3 py-2 text-left hover:bg-surface-2"
              >
                <b className="block text-sm font-semibold">{WIDGETS[id].name}</b>
                <span className="text-xs text-muted">{WIDGETS[id].about}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

// --- the widgets -------------------------------------------------------------------------------

/** A widget's body, measured. Tiles make it as tall as their rows; a list (`fills`: its rows'
 * height, px) shows as many lines as fit the room it's given, its own rows or more when a card
 * beside it is taller (it doesn't hold the card open: a short card shows fewer). */
function Measured({ className, fills, children }: { className: string; fills: number | null; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null)
  const [room, setRoom] = useState<Room>({ width: 0, height: 0, share: 0 })
  useLayoutEffect(() => {
    const el = box.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const measure = () => {
      // (Its card's share of the page's width, as it's shown: a third may be the whole width on
      // a narrow window.)
      const card = el.closest<HTMLElement>('[data-widget]')
      const page = card?.parentElement?.clientWidth
      const share = card && page ? Math.round((card.offsetWidth / page) * 100) / 100 : 0
      setRoom((r) =>
        r.width === el.clientWidth && r.height === el.clientHeight && r.share === share
          ? r
          : { width: el.clientWidth, height: el.clientHeight, share },
      )
    }
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  return (
    <div ref={box} data-body className={`${className} ${fills ? 'relative' : ''}`} style={fills ? { minHeight: fills } : undefined}>
      <RoomOf.Provider value={room}>
        {fills ? <div className="absolute inset-0 overflow-hidden">{children}</div> : children}
      </RoomOf.Provider>
    </div>
  )
}

/** A track's line in a list (px): its picture and padding. */
const LINE_H = 52
/** The narrowest a column of lines is (px), and the gap between columns. */
const LINE_COLUMN = 260
const COLUMN_GAP = 24

/** A list that scrolls up and down in its card; with `columns`, where the card's wider than a
 * third of the page, its lines go down a column as tall as the card and on into the next, as
 * many columns as fit side by side, and sideways to the rest (as Today in music's years do). */
function Scrolling({ children, label, columns = true }: { children: ReactNode; label?: string; columns?: boolean }) {
  const wide = useWide() && columns
  if (wide) return <Sideways label={label}>{children}</Sideways>
  return (
    <div className="h-full overflow-y-auto overscroll-y-contain">
      <ol aria-label={label} className={columns ? 'grid gap-x-6 @lg:grid-cols-2 @5xl:grid-cols-3' : '-mx-3 divide-y divide-border'}>
        {children}
      </ol>
    </div>
  )
}

function Sideways({ children, label }: { children: ReactNode; label?: string }) {
  const { width, height } = useRoom()
  const rows = Math.max(1, Math.floor(height / LINE_H))
  const cols = Math.max(1, Math.floor((width + COLUMN_GAP) / (LINE_COLUMN + COLUMN_GAP)))
  const column = (width - COLUMN_GAP * (cols - 1)) / cols
  const { list, ends, look, arrow } = useSideways(COLUMN_GAP, (rows * LINE_H) / 2)
  return (
    <div className="group/strip relative h-full">
      <ol
        ref={list}
        onScroll={look}
        aria-label={label}
        className="no-scrollbar grid snap-x snap-mandatory overflow-x-auto overscroll-x-contain [&>li]:snap-start"
        style={{
          gridAutoFlow: 'column',
          gridTemplateRows: `repeat(${rows}, ${LINE_H}px)`,
          gridAutoColumns: `${column}px`,
          columnGap: COLUMN_GAP,
        }}
      >
        {children}
      </ol>
      {ends.left && arrow('left')}
      {ends.right && arrow('right')}
    </div>
  )
}

/** Tiles, in the widget's rows (all the same height: a picture and its two lines), the columns
 * filling its width; sideways to the rest (arrows at the ends, or a trackpad, or a swipe). At a
 * third of the page they scroll down instead (`Down`). Without `text` (radios: their names are on them), where the lines would be is a
 * wider gap between the rows. Without `scroll`, only those that fit. */
function Strip({ children, text = true, scroll = true }: { children: ReactNode; text?: boolean; scroll?: boolean }) {
  const { width } = useRoom()
  const rows = useRows()
  const wide = useWide()
  const cols = width ? Math.max(2, Math.floor((width + TILE_GAP) / (TILE_MIN + TILE_GAP))) : 0
  const tile = cols ? (width - TILE_GAP * (cols - 1)) / cols : TILE_MIN
  const items = Children.toArray(children)
  const shown = scroll || !cols ? items : items.slice(0, cols * rows)
  const { list, ends, look, arrow } = useSideways(TILE_GAP, tile / 2)
  if (scroll && width && !wide) return <Down text={text}>{children}</Down>
  return (
    <div className="group/strip relative">
      <ul
        ref={list}
        onScroll={look}
        // (Room all round for a tile's lift and shadow, which the scrolling would cut off: Pop's
        // lifts up and to the left. It snaps inside that room, so the tiles still line up with the
        // widget's title.)
        className={`tile-lift -m-3 grid p-3 ${scroll ? 'no-scrollbar snap-x snap-mandatory scroll-px-3 overflow-x-auto overscroll-x-contain [&>li]:snap-start' : ''}`}
        style={
          cols
            ? {
                gap: TILE_GAP,
                gridAutoFlow: scroll ? 'column' : 'row',
                gridTemplateRows: scroll ? `repeat(${rows}, auto)` : undefined,
                rowGap: text ? TILE_GAP : TILE_GAP + TEXT_H,
                gridAutoColumns: scroll ? `${tile}px` : undefined,
                gridTemplateColumns: scroll ? undefined : `repeat(${cols}, minmax(0, 1fr))`,
              }
            : { gap: TILE_GAP, gridTemplateColumns: `repeat(auto-fill, minmax(${TILE_MIN}px, 1fr))` }
        }
      >
        {shown}
      </ul>
      {scroll && ends.left && arrow('left')}
      {scroll && ends.right && arrow('right')}
    </div>
  )
}
/** Tiles at a third of the page: a grid two (or more) across that scrolls down, as tall as the
 * widget's rows of them, or its card where a card beside it makes that taller. */
/** The tiles scrolled past fade out at the edges, rather than stopping at a line. */
const FADE_EDGES = 'linear-gradient(to bottom, transparent, black 10px, black calc(100% - 12px), transparent)'
function Down({ children, text }: { children: ReactNode; text: boolean }) {
  const { width } = useRoom()
  const rows = useRows()
  const cols = Math.max(2, Math.floor((width + TILE_GAP) / (TILE_DOWN + TILE_GAP)))
  const tile = (width - TILE_GAP * (cols - 1)) / cols
  const rowGap = text ? TILE_GAP : TILE_GAP + TEXT_H
  const tall = rows * (tile + (text ? TEXT_H : 0)) + (rows - 1) * rowGap
  return (
    <div className="relative h-full" style={{ minHeight: tall }}>
      <ul
        // (Room around for a tile's lift and shadow, which the scrolling would cut off.)
        className="tile-lift absolute -inset-3 grid content-start overflow-y-auto overscroll-y-contain p-3"
        style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, columnGap: TILE_GAP, rowGap, maskImage: FADE_EDGES }}
      >
        {children}
      </ul>
    </div>
  )
}
const Empty = ({ text }: { text: string }) => <p className="text-sm text-muted">{text}</p>

/** The albums played lately: from the listening history (every play, Plexamp's and radios'
 * too), else Plex's own "recently played". */
function RecentlyPlayed({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const recent = useQuery({
    queryKey: ['player', serverId, 'recent'],
    queryFn: () =>
      unwrap(api.GET('/api/servers/{server_id}/player/recent', { params: { path: { server_id: serverId }, query: { limit: n } } })),
    staleTime: 60_000,
  })
  const hubs = useQuery({
    queryKey: ['player', serverId, 'hubs'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/player/hubs', { params: { path: { server_id: serverId } } })),
    staleTime: 60_000,
    enabled: recent.isSuccess && recent.data.length === 0,
  })
  if (recent.isPending) return <Spinner />
  if (recent.isError) return <Notice tone="error">{errorMessage(recent.error)}</Notice>
  const albums = recent.data.length
    ? recent.data.slice(0, n)
    : (hubs.data?.find((h) => h.id === 'music.recent.played')?.items ?? []).filter((i) => i.kind === 'album').slice(0, n)
  if (!albums.length && hubs.isPending && hubs.fetchStatus !== 'idle') return <Spinner />
  if (!albums.length) return <Empty text="Nothing played lately." />
  return (
    <Strip>
      {albums.map((a) => (
        <AlbumTile
          key={a.rating_key}
          serverId={serverId}
          album={{ rating_key: a.rating_key, title: a.title, thumb: a.thumb, artist_title: a.subtitle, artist_rating_key: null }}
        />
      ))}
    </Strip>
  )
}

function TopAlbums({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const month = useStatsOverview('30d', serverId)
  if (month.isPending) return <Spinner />
  const albums = (month.data?.top_albums ?? []).filter((a) => a.rating_key).slice(0, n)
  if (!albums.length) return <Empty text="Nothing played this month yet." />
  return (
    <Strip>
      {albums.map((a) => (
        <AlbumTile
          key={a.rating_key}
          serverId={serverId}
          album={{ rating_key: a.rating_key!, title: a.name, thumb: a.thumb, artist_title: a.artist, artist_rating_key: null }}
        />
      ))}
    </Strip>
  )
}

function TopArtists({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const month = useStatsOverview('30d', serverId)
  if (month.isPending) return <Spinner />
  const artists = (month.data?.top_artists ?? []).filter((a) => a.rating_key).slice(0, n)
  if (!artists.length) return <Empty text="Nobody played this month yet." />
  return (
    <Strip>
      {artists.map((a) => (
        <ArtistTile key={a.rating_key} serverId={serverId} artist={{ key: a.rating_key!, name: a.name, thumb: a.thumb }} />
      ))}
    </Strip>
  )
}

/** Islands and hubs: your artists by how many of their similar artists (Plex's lists, either
 * way) are in your library, the fewest or the most. */
function ArtistLinks({ serverId, order }: { serverId: number; order: 'islands' | 'hubs' }) {
  const found = useQuery({
    queryKey: ['servers', serverId, 'library', 'artist-links', order],
    queryFn: () =>
      unwrap(
        api.GET('/api/servers/{server_id}/library/artist-links', {
          params: { path: { server_id: serverId }, query: { order, limit: MOST_TILES } },
        }),
      ),
    staleTime: 10 * 60_000,
  })
  if (found.isPending) return <Spinner />
  const artists = found.data ?? []
  if (!artists.length) return <Empty text="Plex hasn't said which artists are similar yet (it does once the library's synced)." />
  return (
    <Strip>
      {artists.map((a) => (
        <ArtistTile
          key={a.rating_key}
          serverId={serverId}
          artist={{ key: a.rating_key, name: a.title, thumb: a.thumb }}
          note={a.links === 0 ? 'No similar artists here' : `${a.links} similar ${a.links === 1 ? 'artist' : 'artists'} here`}
        />
      ))}
    </Strip>
  )
}

/** Scrobbled, not in your library: as many as fit. */
function MissingArtists({ serverId }: { serverId: number }) {
  const { height } = useRoom()
  return <ScrobbledMissing serverId={serverId} rows={height ? Math.max(1, Math.floor(height / 32)) : 6} />
}

function ArtistTile({
  serverId,
  artist,
  note,
}: {
  serverId: number
  artist: { key: number; name: string; thumb: string | null }
  note?: string
}) {
  const target: MenuTarget = { kind: 'artist', serverId, key: artist.key, title: artist.name, thumb: artist.thumb }
  const menu = useMenuOpeners(target)
  return (
    <li className="group relative min-w-0 text-center" {...menu.props}>
      <Link to={`/library/artists/${artist.key}`} className="block" onClick={(e) => menu.tapped(e)}>
        <img
          src={imageUrl(serverId, artist.thumb, 300) ?? undefined}
          alt=""
          className="aspect-square w-full rounded-full bg-surface-2 object-cover shadow"
          loading="lazy"
        />
        <span className="mt-2 block truncate text-sm font-medium">{artist.name}</span>
        {note && <span className="block truncate text-xs text-muted">{note}</span>}
      </Link>
      {!menu.twoTap && (
        <span className="absolute right-1 top-1 rounded-full bg-black/55 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100 [&>button]:text-white">
          <MoreButton target={target} />
        </span>
      )}
    </li>
  )
}

type Song = {
  key: number
  title: string
  artist: string | null
  album: string | null
  albumKey: number | null
  artistKey?: number | null
  thumb: string | null
  note?: string
}

/** Tracks in columns (as many as the card has room for): a click plays them from there; right
 * click (or …) for the menu. */
function Songs({ serverId, songs: all, label }: { serverId: number; songs: Song[]; label: string }) {
  const player = usePlayer()
  // All of them, scrolling up and down in the card (sideways, in columns, where it's wide).
  const songs = all.slice(0, MOST_TILES)
  const nowKey = player.serverId === serverId ? player.items[player.index]?.rating_key : null
  return (
    <Scrolling label={label}>
      {songs.map((s, i) => {
        const target: MenuTarget = {
          kind: 'song',
          serverId,
          key: s.key,
          title: s.title,
          artist: s.artist,
          album: s.album,
          albumKey: s.albumKey,
          artistKey: s.artistKey,
          thumb: s.thumb,
          songs: songs.map((x) => x.key),
        }
        return (
          <li key={s.key} className="group flex items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-surface-2" {...menuProps(target)}>
            <button
              type="button"
              onClick={() => void start(serverId, { kind: 'songs', rating_keys: songs.map((x) => x.key), start_rating_key: s.key }, label)}
              className="flex min-w-0 flex-1 items-center gap-3 text-left"
              aria-label={`Play ${s.title}`}
              data-click="play"
            >
              <span className="relative size-10 shrink-0">
                <img
                  src={imageUrl(serverId, s.thumb, 96) ?? undefined}
                  alt=""
                  className="size-10 rounded bg-surface-2 object-cover"
                  loading="lazy"
                />
                <span
                  className="absolute inset-0 hidden items-center justify-center rounded bg-black/45 text-white group-hover:flex"
                  aria-hidden
                >
                  ▶
                </span>
              </span>
              <span className="min-w-0">
                <span className={`block truncate text-sm ${nowKey === s.key ? 'text-accent' : ''}`}>{s.title}</span>
                <span className="block truncate text-xs text-muted">{[s.artist, s.note].filter(Boolean).join(' · ')}</span>
              </span>
            </button>
            <span className="text-xs text-muted tabular-nums">{i + 1}</span>
            <MoreButton target={target} className="opacity-0 group-hover:opacity-100 focus-visible:opacity-100" />
          </li>
        )
      })}
    </Scrolling>
  )
}

function OnRepeat({ serverId }: { serverId: number }) {
  const month = useStatsOverview('30d', serverId)
  if (month.isPending) return <Spinner />
  // (A top track's rating_key is its album's: the track itself is track_rating_key.)
  const songs = (month.data?.top_tracks ?? []).filter((t) => t.track_rating_key)
  if (!songs.length) return <Empty text="Nothing on repeat this month yet." />
  return (
    <Songs
      serverId={serverId}
      label="On repeat"
      songs={songs.map((t) => ({
        key: t.track_rating_key!,
        title: t.name,
        artist: t.artist,
        album: null,
        albumKey: t.rating_key,
        artistKey: t.artist_rating_key,
        thumb: t.thumb,
        note: `${t.listens}×`,
      }))}
    />
  )
}

function Rediscover({ serverId }: { serverId: number }) {
  const found = useRediscover(serverId)
  if (found.isPending) return <Spinner />
  const songs = found.data?.forgotten.items ?? []
  if (!songs.length) return <Empty text="Nothing to rediscover: you've been playing your favourites." />
  return (
    <Songs
      serverId={serverId}
      label="Rediscover"
      songs={songs.map((t) => ({
        key: t.rating_key,
        title: t.title,
        artist: t.artist,
        album: t.album,
        albumKey: t.album_rating_key,
        artistKey: t.artist_rating_key,
        thumb: t.thumb,
      }))}
    />
  )
}

function RecentlyAdded({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const recent = useQuery({
    queryKey: ['servers', serverId, 'library', 'recent', 'album', n],
    queryFn: () =>
      unwrap(
        api.GET('/api/servers/{server_id}/library/recent', {
          params: { path: { server_id: serverId }, query: { kind: 'album', limit: n } },
        }),
      ),
  })
  if (recent.isPending) return <Spinner />
  if (!Array.isArray(recent.data) || !recent.data.length) return <Empty text="Nothing new yet." />
  return (
    <Strip>
      {recent.data.map((a) => (
        <AlbumTile
          key={a.rating_key}
          serverId={serverId}
          album={{ rating_key: a.rating_key, title: a.title, thumb: a.thumb, artist_title: a.subtitle, artist_rating_key: null }}
        />
      ))}
    </Strip>
  )
}

/** Your stations, then Plex's radios: one strip (no text under them: their names are on them). */
function Radios({ serverId }: { serverId: number }) {
  const mine = useRadioStations(serverId)
  const plex = usePlexStations(serverId)
  const player = usePlayer()
  if (mine.isPending || plex.isPending) return <Spinner />
  const ours = mine.data ?? []
  const theirs = plex.data ?? []
  if (!ours.length && !theirs.length) return <Empty text="No radios yet: make a station on Radios." />
  return (
    <Strip>
      {ours.map((st) => (
        <li key={`mine-${st.id}`}>
          <StationTile serverId={serverId} station={st} />
        </li>
      ))}
      {theirs.map((s, i) => (
        <li key={s.station}>
          <RadioTile
            serverId={serverId}
            station={s}
            colour={RADIO_COLOURS[i % RADIO_COLOURS.length]}
            playing={player.label === s.title && player.status !== 'idle'}
          />
        </li>
      ))}
    </Strip>
  )
}

/** What you played this week last year: its albums, most played first. */
function YearAgo({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const then = useStatsOverview('yearago', serverId)
  if (then.isPending) return <Spinner />
  const albums = (then.data?.top_albums ?? []).filter((a) => a.rating_key).slice(0, n)
  if (!albums.length) return <Empty text="Nothing played this week last year." />
  return (
    <Strip scroll={false}>
      {albums.map((a) => (
        <AlbumTile
          key={a.rating_key}
          serverId={serverId}
          album={{ rating_key: a.rating_key!, title: a.name, thumb: a.thumb, artist_title: a.artist, artist_rating_key: null }}
        />
      ))}
    </Strip>
  )
}

/** Gigs coming up near you by the artists you listen to (Explore's gigs); the ones you've got
 * tickets for first. */
function Gigs({ serverId }: { serverId: number }) {
  const { height } = useRoom()
  const settings = useLiveSettings()
  const shows = useLiveShows({}, false)
  if (settings.isPending || shows.isPending) return <Spinner />
  if (!settings.data?.place_name)
    return (
      <p className="text-sm text-muted">
        Set your place on{' '}
        <Link to="/gigs" className="text-accent hover:underline">
          Gigs
        </Link>{' '}
        (in Explore) to see gigs near you by the artists you listen to.
      </p>
    )
  const list = (shows.data?.shows ?? []).filter((show) => !isOver(show))
  // The ones you've got tickets for, all of them (scrolling to the rest of those), then
  // others, as many as the card has room for.
  const tickets = list.filter((x) => x.got_ticket)
  const fit = height ? Math.max(1, Math.floor(height / GIG_H)) : 4
  const ordered = [...tickets, ...list.filter((x) => !x.got_ticket)].slice(0, Math.max(fit, tickets.length))
  if (!ordered.length) return <Empty text="No gigs found near you yet." />
  return (
    <Scrolling label="Gigs coming up" columns={false}>
      {ordered.map((show) => (
        <GigRow key={show.id} show={show} serverId={serverId} />
      ))}
    </Scrolling>
  )
}

/** Plex's own mixes ("Mixes for you"): a click plays one; the bookmark keeps it as a playlist
 * in Plex (its tracks as they are now). */
function PlexMixes({ serverId }: { serverId: number }) {
  const mixes = usePlexMixes(serverId)
  if (mixes.isPending) return <Spinner />
  if (!mixes.data?.length) return <Empty text="Plex has no mixes for this library yet (they need Plex Pass and its sonic analysis)." />
  return (
    <Strip>
      {mixes.data.slice(0, MOST_TILES).map((m) => (
        <MixTile key={m.key} serverId={serverId} mix={m} />
      ))}
    </Strip>
  )
}

/** A mix's picture: Plex's, else (when the app can't show Plex's) its albums' covers. */
function MixPicture({ serverId, mix: m }: { serverId: number; mix: PlexMix }) {
  const box = 'aspect-square w-full overflow-hidden rounded-lg bg-surface-2 shadow'
  const covers = m.covers ?? []
  if (!m.thumb && covers.length >= 4)
    return (
      <span className={`grid grid-cols-2 ${box}`} aria-hidden>
        {covers.slice(0, 4).map((c) => (
          <img key={c} src={imageUrl(serverId, c, 200) ?? undefined} alt="" loading="lazy" className="size-full object-cover" />
        ))}
      </span>
    )
  const src = m.thumb ?? covers[0]
  return src ? (
    <img src={imageUrl(serverId, src, 300) ?? undefined} alt="" className={`${box} object-cover`} loading="lazy" />
  ) : (
    <span className={`block ${box}`} aria-hidden />
  )
}

function MixTile({ serverId, mix: m }: { serverId: number; mix: PlexMix }) {
  const [keeping, setKeeping] = useState(false)
  const play = () => void start(serverId, { kind: 'mix', mix: m.key }, m.title)
  const keep = async () => {
    setKeeping(true)
    try {
      const keys = await fetchMixTracks(serverId, m.key)
      if (!keys.length) throw new Error(`${m.title} has no tracks to keep.`)
      await unwrap(
        api.POST('/api/servers/{server_id}/playlists/import', {
          params: { path: { server_id: serverId } },
          body: { name: m.title, rating_keys: keys },
        }),
      )
      showNote(`Kept: “${m.title}” is a playlist in Plex now`)
    } catch (error) {
      showError(errorMessage(error))
    } finally {
      setKeeping(false)
    }
  }
  return (
    <li className="group relative min-w-0">
      <button type="button" onClick={play} aria-label={`Play ${m.title}`} data-click="play" className="block w-full text-left">
        <MixPicture serverId={serverId} mix={m} />
        <span className="mt-2 block truncate text-sm font-medium">{m.title}</span>
        {m.subtitle && <span className="block truncate text-xs text-muted">{m.subtitle}</span>}
      </button>
      <div className="absolute right-2 top-2 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
        <Tooltip content="Keep it as a playlist">
          <button
            type="button"
            aria-label={`Keep ${m.title} as a playlist`}
            disabled={keeping}
            onClick={() => void keep()}
            className="flex size-8 items-center justify-center rounded-full bg-black/55 text-white hover:bg-black/70 disabled:opacity-60"
          >
            <svg
              viewBox="0 0 24 24"
              className="size-4"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d="M6 3h12v18l-6-4-6 4z" />
            </svg>
          </button>
        </Tooltip>
      </div>
    </li>
  )
}
