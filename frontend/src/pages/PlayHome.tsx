import { useQuery } from '@tanstack/react-query'
import { Children, createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { YourStations } from '../components/RadioStations'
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
import { isOver } from '../live'
import { useLibraryServer } from '../components/useLibraryServer'
import { showError, showNote, start, usePlayer } from '../player/engine'
import { fetchMixTracks, usePlexMixes, type PlexMix } from '../api/player'
import { openQuickMenu, useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { AlbumTile, Stations } from './PlayPages'
import { shownWidgets, STANDARD } from '../player/home'

/**
 * Play mode's home: widgets, as in Plexamp (and the Play mockup). Each person has their own,
 * edited on the page: the pencil, then add a widget (at the top), drag one by its handle,
 * size it by its corner (a third, a half or the whole width; one to three rows high), hide it
 * (the red ✕); Done, or Reset (asked first). Each in its own card, side by side as they fit.
 * Saved to the account.
 */

/** A widget's size: how wide its card is (in sixths of the page: a third, a half, the whole)
 * and how high (in rows: a row of tiles with their titles). (Where there isn't room, half and a
 * third go to the whole width, then a third to half.) */
export type Box = { w: 2 | 3 | 6; h: 1 | 2 | 3 }
/** The old sizes (S, M, L), as boxes. */
export type Size = 's' | 'm' | 'l'
const OF_SIZE: Record<Size, Box> = { s: { w: 2, h: 1 }, m: { w: 3, h: 1 }, l: { w: 6, h: 1 } }
const SIZE_OF: Record<Box['w'], Size> = { 2: 's', 3: 'm', 6: 'l' }
const WIDTHS: Box['w'][] = [2, 3, 6]
const WIDTH_NAMES: Record<Box['w'], string> = { 2: 'a third', 3: 'half', 6: 'the whole width' }
type Widget = { name: string; about: string; size: Size; body: (serverId: number) => ReactNode }
const SizeOf = createContext<Size>('m')
const useSize = () => useContext(SizeOf)
/** Each card's width in the page's six columns (measured against the space the page has, which
 * the panels beside it take from). */
const SPAN: Record<Box['w'], string> = {
  2: 'col-span-6 @2xl:col-span-3 @5xl:col-span-2',
  3: 'col-span-6 @2xl:col-span-3',
  6: 'col-span-6',
}
/** A row's height (px): a tile with its two lines of text; and the cards' gap. */
const ROW_H = 196
const CARD_GAP = 20
/** At most this many covers in a row (as many as fit in the card are shown). */
const MOST_TILES = 12
/** A cover's least width in a row (px), and the gap between them. */
const TILE_MIN = 132
const TILE_GAP = 16
/** Tracks in a list (one column in a small card, two or three in wider ones), and gigs. */
const SONGS: Record<Size, number> = { s: 4, m: 6, l: 12 }
const GIGS: Record<Size, number> = { s: 3, m: 4, l: 6 }

const WIDGETS: Record<string, Widget> = {
  played: { name: 'Recently played', size: 'l', about: 'The albums you played lately', body: (id) => <RecentlyPlayed serverId={id} /> },
  radios: {
    name: 'Your radios',
    size: 'l',
    about: "Your stations, and Plex's radios for your library",
    body: (id) => <Radios serverId={id} />,
  },
  repeat: { name: 'On repeat', size: 'm', about: 'The tracks you keep coming back to (30 days)', body: (id) => <OnRepeat serverId={id} /> },
  artists: { name: "Artists you're into", size: 'l', about: "Who you've played most this month", body: (id) => <TopArtists serverId={id} /> },
  albums: { name: 'Albums in rotation', size: 'l', about: 'The albums you played most this month', body: (id) => <TopAlbums serverId={id} /> },
  rediscover: { name: 'Rediscover', size: 'm', about: "Tracks you loved and haven't played for a while", body: (id) => <Rediscover serverId={id} /> },
  mixes: { name: 'Mixes for you', size: 'l', about: "Plex's own mixes for your library, as in Plexamp", body: (id) => <PlexMixes serverId={id} /> },
  added: { name: 'Recently added', size: 'l', about: 'New in your library', body: (id) => <RecentlyAdded serverId={id} /> },
  yearago: { name: 'A year ago', size: 'm', about: 'What you played this week last year', body: (id) => <YearAgo serverId={id} /> },
  gigs: { name: 'Gigs coming up', size: 'm', about: 'Gigs near you by the artists you listen to (from Explore)', body: (id) => <Gigs serverId={id} /> },
}

export function PlayHomePage() {
  const { active, blocker } = useLibraryServer()
  const me = useMe()
  const save = useSetPreferences()
  const [editing, setEditing] = useState(false)
  const [order, setOrder] = useState<string[] | null>(null) // (while editing)
  const [sized, setSized] = useState<Record<string, Box> | null>(null) // (while editing)
  const [resetting, setResetting] = useState(false)
  if (blocker) return blocker
  const serverId = active!.id
  const saved = shownWidgets(me.data?.preferences?.play_home, Object.keys(WIDGETS))
  const shown = order ?? saved
  const savedBoxes = (): Record<string, Box> => ({
    // (Sized before boxes: S, M and L, one row high.)
    ...Object.fromEntries(Object.entries(me.data?.preferences?.play_home_sizes ?? {}).map(([id, s]) => [id, OF_SIZE[s]])),
    ...me.data?.preferences?.play_home_boxes,
  })
  const boxes: Record<string, Box> = { ...Object.fromEntries(Object.entries(WIDGETS).map(([id, w]) => [id, OF_SIZE[w.size]])), ...(sized ?? savedBoxes()) }
  const put = (next: string[]) => {
    setOrder(next)
    save.mutate({ play_home: next })
  }
  const resize = (id: string, box: Box) => {
    const next = { ...(sized ?? savedBoxes()), [id]: box }
    setSized(next)
    save.mutate({ play_home_boxes: next })
  }
  return (
    <div>
      <div className="mb-6 flex items-center justify-between gap-3">
        <h1 className="font-display text-3xl font-bold tracking-tight">Home</h1>
        {editing ? (
          <div className="flex items-center gap-2">
            <Tooltip content="Back to the standard widgets, at their standard sizes">
              <button type="button" onClick={() => setResetting(true)} className="rounded-full px-3 py-1.5 text-sm text-muted hover:text-text">
                Reset
              </button>
            </Tooltip>
            <button
              type="button"
              onClick={() => {
                setEditing(false)
                setOrder(null)
                setSized(null)
              }}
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
                setOrder(saved)
                setSized(savedBoxes())
                setEditing(true)
              }}
              className="flex size-9 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
            >
              <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
              </svg>
            </button>
          </Tooltip>
        )}
      </div>
      {/* (Added at the top, where it's seen.) */}
      {editing && <AddWidget hidden={Object.keys(WIDGETS).filter((id) => !shown.includes(id))} onAdd={(id) => put([id, ...shown])} />}
      <WidgetList serverId={serverId} shown={shown} boxes={boxes} editing={editing} onChange={put} onResize={resize} />
      {resetting && (
        <Dialog title="Reset your home?" onClose={() => setResetting(false)} panelClassName="w-full max-w-md">
          <div className="space-y-4 text-sm">
            <p>Your widgets go back to the standard set, in the standard order and sizes.</p>
            <div className="flex gap-2">
              <Button
                onClick={() => {
                  setOrder(STANDARD)
                  setSized({})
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
      {!editing && shown.length === 0 && (
        <p className="text-sm text-muted">Nothing here: the pencil adds widgets.</p>
      )}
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
}: {
  serverId: number
  shown: string[]
  boxes: Record<string, Box>
  editing: boolean
  onChange: (next: string[]) => void
  onResize: (id: string, box: Box) => void
}) {
  const list = useRef<HTMLDivElement>(null)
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
        child.animate?.([{ transform: `translate(${was.x - now.left}px, ${was.y - now.top}px)` }, { transform: 'none' }], { duration: 240, easing: 'cubic-bezier(.2,.8,.2,1)' })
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
  const outline = (card: HTMLElement, box: Box, was: Box) => {
    const all = list.current!.clientWidth
    const col = (all - 5 * CARD_GAP) / 6
    // (Where there isn't room for a third or a half, it's the whole width anyway.)
    const shown = card.offsetWidth >= all - 1 && was.w !== 6 ? all : box.w * col + (box.w - 1) * CARD_GAP
    return { width: Math.min(all, shown), height: card.offsetHeight + (box.h - was.h) * (ROW_H + TILE_GAP) }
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
      const rows = was.h + (ev.clientY - top.bottom) / (ROW_H + TILE_GAP)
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
      key === 'ArrowRight' ? { ...was, w: WIDTHS[Math.min(2, i + 1)] }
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
            className={`relative flex min-w-0 flex-col rounded-2xl border bg-surface p-4 sm:p-5 ${SPAN[box.w]} ${editing ? 'border-dashed border-border' : 'border-border'} ${lifted ? 'z-10 border-solid border-accent shadow-2xl' : ''}`}
            style={lifted ? { transform: `translate(${drag.dx}px, ${drag.dy}px)` } : undefined}
          >
            <div className="mb-3 flex items-center gap-2">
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
              <h2 className="min-w-0 truncate font-display text-xl font-bold tracking-tight">{w.name}</h2>
            </div>
            <div className={`@container flex-1 ${editing ? 'pointer-events-none opacity-80' : ''}`} style={{ minHeight: box.h * ROW_H + (box.h - 1) * TILE_GAP }}>
              <SizeOf.Provider value={size}>{w.body(serverId)}</SizeOf.Provider>
            </div>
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
                    <svg viewBox="0 0 24 24" className="size-3.5" fill="none" stroke="currentColor" strokeWidth={3} strokeLinecap="round" aria-hidden>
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
                    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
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

/** Covers in one row: as many as fit in the card (each at least TILE_MIN wide). */
function Row({ children }: { children: ReactNode }) {
  const row = useRef<HTMLUListElement>(null)
  const [fits, setFits] = useState<number | null>(null)
  useLayoutEffect(() => {
    const el = row.current
    if (!el || typeof ResizeObserver === 'undefined') return
    const measure = () => el.clientWidth && setFits(Math.max(2, Math.floor((el.clientWidth + TILE_GAP) / (TILE_MIN + TILE_GAP))))
    measure()
    const watch = new ResizeObserver(measure)
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  const items = Children.toArray(children)
  return (
    <ul
      ref={row}
      className="grid"
      style={{ gap: TILE_GAP, gridTemplateColumns: fits ? `repeat(${fits}, minmax(0, 1fr))` : `repeat(auto-fill, minmax(${TILE_MIN}px, 1fr))` }}
    >
      {fits ? items.slice(0, fits) : items}
    </ul>
  )
}
const Empty = ({ text }: { text: string }) => <p className="text-sm text-muted">{text}</p>

/** The albums played lately: from the listening history (every play, Plexamp's and radios'
 * too), else Plex's own "recently played". */
function RecentlyPlayed({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const recent = useQuery({
    queryKey: ['player', serverId, 'recent'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/player/recent', { params: { path: { server_id: serverId }, query: { limit: n } } })),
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
    <Row>
      {albums.map((a) => (
        <AlbumTile key={a.rating_key} serverId={serverId} album={{ rating_key: a.rating_key, title: a.title, thumb: a.thumb, artist_title: a.subtitle, artist_rating_key: null }} />
      ))}
    </Row>
  )
}

function TopAlbums({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const month = useStatsOverview('30d', serverId)
  if (month.isPending) return <Spinner />
  const albums = (month.data?.top_albums ?? []).filter((a) => a.rating_key).slice(0, n)
  if (!albums.length) return <Empty text="Nothing played this month yet." />
  return (
    <Row>
      {albums.map((a) => (
        <AlbumTile key={a.rating_key} serverId={serverId} album={{ rating_key: a.rating_key!, title: a.name, thumb: a.thumb, artist_title: a.artist, artist_rating_key: null }} />
      ))}
    </Row>
  )
}

function TopArtists({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const month = useStatsOverview('30d', serverId)
  if (month.isPending) return <Spinner />
  const artists = (month.data?.top_artists ?? []).filter((a) => a.rating_key).slice(0, n)
  if (!artists.length) return <Empty text="Nobody played this month yet." />
  return (
    <Row>
      {artists.map((a) => (
        <ArtistTile key={a.rating_key} serverId={serverId} artist={{ key: a.rating_key!, name: a.name, thumb: a.thumb }} />
      ))}
    </Row>
  )
}

function ArtistTile({ serverId, artist }: { serverId: number; artist: { key: number; name: string; thumb: string | null } }) {
  const target: MenuTarget = { kind: 'artist', serverId, key: artist.key, title: artist.name, thumb: artist.thumb }
  const menu = useMenuOpeners(target)
  return (
    <li className="group relative min-w-0 text-center" onContextMenu={menu.onContextMenu}>
      <Link to={`/library/artists/${artist.key}`} className="block" onClick={(e) => menu.tapped(e)}>
        <img src={imageUrl(serverId, artist.thumb, 300) ?? undefined} alt="" className="aspect-square w-full rounded-full bg-surface-2 object-cover shadow" loading="lazy" />
        <span className="mt-2 block truncate text-sm font-medium">{artist.name}</span>
      </Link>
      {!menu.twoTap && (
        <span className="absolute right-1 top-1 rounded-full bg-black/55 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100 [&>button]:text-white">
          <MoreButton target={target} />
        </span>
      )}
    </li>
  )
}

type Song = { key: number; title: string; artist: string | null; album: string | null; albumKey: number | null; artistKey?: number | null; thumb: string | null; note?: string }

/** Tracks in columns (as many as the card has room for): a click plays them from there; right
 * click (or …) for the menu. */
function Songs({ serverId, songs, label }: { serverId: number; songs: Song[]; label: string }) {
  const player = usePlayer()
  const nowKey = player.serverId === serverId ? player.items[player.index]?.rating_key : null
  return (
    <ol className="grid gap-x-6 @lg:grid-cols-2 @5xl:grid-cols-3">
      {songs.map((s, i) => {
        const target: MenuTarget = { kind: 'song', serverId, key: s.key, title: s.title, artist: s.artist, album: s.album, albumKey: s.albumKey, artistKey: s.artistKey, thumb: s.thumb, songs: songs.map((x) => x.key) }
        return (
          <li key={s.key} className="group flex items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-surface-2" onContextMenu={(e) => {
            e.preventDefault()
            openQuickMenu(target, { x: e.clientX, y: e.clientY })
          }}>
            <button
              type="button"
              onClick={() => void start(serverId, { kind: 'songs', rating_keys: songs.map((x) => x.key), start_rating_key: s.key }, label)}
              className="flex min-w-0 flex-1 items-center gap-3 text-left"
              aria-label={`Play ${s.title}`}
            >
              <span className="relative size-10 shrink-0">
                <img src={imageUrl(serverId, s.thumb, 96) ?? undefined} alt="" className="size-10 rounded bg-surface-2 object-cover" loading="lazy" />
                <span className="absolute inset-0 hidden items-center justify-center rounded bg-black/45 text-white group-hover:flex" aria-hidden>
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
    </ol>
  )
}

function OnRepeat({ serverId }: { serverId: number }) {
  const n = SONGS[useSize()]
  const month = useStatsOverview('30d', serverId)
  if (month.isPending) return <Spinner />
  // (A top track's rating_key is its album's: the track itself is track_rating_key.)
  const songs = (month.data?.top_tracks ?? []).filter((t) => t.track_rating_key).slice(0, n)
  if (!songs.length) return <Empty text="Nothing on repeat this month yet." />
  return (
    <Songs
      serverId={serverId}
      label="On repeat"
      songs={songs.map((t) => ({ key: t.track_rating_key!, title: t.name, artist: t.artist, album: null, albumKey: t.rating_key, artistKey: t.artist_rating_key, thumb: t.thumb, note: `${t.listens}×` }))}
    />
  )
}

function Rediscover({ serverId }: { serverId: number }) {
  const n = SONGS[useSize()]
  const found = useRediscover(serverId)
  if (found.isPending) return <Spinner />
  const songs = (found.data?.forgotten.items ?? []).slice(0, n)
  if (!songs.length) return <Empty text="Nothing to rediscover: you've been playing your favourites." />
  return (
    <Songs
      serverId={serverId}
      label="Rediscover"
      songs={songs.map((t) => ({ key: t.rating_key, title: t.title, artist: t.artist, album: t.album, albumKey: t.album_rating_key, artistKey: t.artist_rating_key, thumb: t.thumb }))}
    />
  )
}

function RecentlyAdded({ serverId }: { serverId: number }) {
  const n = MOST_TILES
  const recent = useQuery({
    queryKey: ['servers', serverId, 'library', 'recent', 'album', n],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/library/recent', { params: { path: { server_id: serverId }, query: { kind: 'album', limit: n } } })),
  })
  if (recent.isPending) return <Spinner />
  if (!Array.isArray(recent.data) || !recent.data.length) return <Empty text="Nothing new yet." />
  return (
    <Row>
      {recent.data.map((a) => (
        <AlbumTile key={a.rating_key} serverId={serverId} album={{ rating_key: a.rating_key, title: a.title, thumb: a.thumb, artist_title: a.subtitle, artist_rating_key: null }} />
      ))}
    </Row>
  )
}

/** Your stations and Plex's radios (bigger tiles when large). */
function Radios({ serverId }: { serverId: number }) {
  const large = useSize() === 'l'
  return (
    <div className="space-y-4">
      <YourStations serverId={serverId} large={large} />
      <Stations serverId={serverId} large={large} />
    </div>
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
    <Row>
      {albums.map((a) => (
        <AlbumTile key={a.rating_key} serverId={serverId} album={{ rating_key: a.rating_key!, title: a.name, thumb: a.thumb, artist_title: a.artist, artist_rating_key: null }} />
      ))}
    </Row>
  )
}

/** Gigs coming up near you by the artists you listen to (Explore's gigs); the ones you've got
 * tickets for first. */
function Gigs({ serverId }: { serverId: number }) {
  const n = GIGS[useSize()]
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
  const ordered = [...list.filter((x) => x.got_ticket), ...list.filter((x) => !x.got_ticket)].slice(0, n)
  if (!ordered.length) return <Empty text="No gigs found near you yet." />
  return (
    <ul className="-mx-3 divide-y divide-border">
      {ordered.map((show) => (
        <GigRow key={show.id} show={show} serverId={serverId} />
      ))}
    </ul>
  )
}

/** Plex's own mixes ("Mixes for you"): a click plays one; the bookmark keeps it as a playlist
 * in Plex (its tracks as they are now). */
function PlexMixes({ serverId }: { serverId: number }) {
  const mixes = usePlexMixes(serverId)
  if (mixes.isPending) return <Spinner />
  if (!mixes.data?.length) return <Empty text="Plex has no mixes for this library yet (they need Plex Pass and its sonic analysis)." />
  return (
    <Row>
      {mixes.data.slice(0, MOST_TILES).map((m) => (
        <MixTile key={m.key} serverId={serverId} mix={m} />
      ))}
    </Row>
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
  return src ? <img src={imageUrl(serverId, src, 300) ?? undefined} alt="" className={`${box} object-cover`} loading="lazy" /> : <span className={`block ${box}`} aria-hidden />
}

function MixTile({ serverId, mix: m }: { serverId: number; mix: PlexMix }) {
  const [keeping, setKeeping] = useState(false)
  const play = () => void start(serverId, { kind: 'mix', mix: m.key }, m.title)
  const keep = async () => {
    setKeeping(true)
    try {
      const keys = await fetchMixTracks(serverId, m.key)
      if (!keys.length) throw new Error(`${m.title} has no tracks to keep.`)
      await unwrap(api.POST('/api/servers/{server_id}/playlists/import', { params: { path: { server_id: serverId } }, body: { name: m.title, rating_keys: keys } }))
      showNote(`Kept: “${m.title}” is a playlist in Plex now`)
    } catch (error) {
      showError(errorMessage(error))
    } finally {
      setKeeping(false)
    }
  }
  return (
    <li className="group relative min-w-0">
      <button type="button" onClick={play} aria-label={`Play ${m.title}`} className="block w-full text-left">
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
            <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M6 3h12v18l-6-4-6 4z" />
            </svg>
          </button>
        </Tooltip>
      </div>
    </li>
  )
}

