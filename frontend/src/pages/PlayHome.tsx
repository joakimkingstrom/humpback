import { useQuery } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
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
import { start, usePlayer } from '../player/engine'
import { openQuickMenu, useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { AlbumTile, Stations } from './PlayPages'
import { shownWidgets, STANDARD } from '../player/home'

/**
 * Play mode's home: widgets, as in Plexamp (and the Play mockup). Each person has their own,
 * edited on the page: the pencil, then add a widget (at the top), drag one by its handle,
 * size it (S, M, L), hide it; Done, or Reset (asked first). Each in its own card. Saved to the
 * account.
 */

type Widget = { name: string; about: string; body: (serverId: number) => ReactNode }

/** A widget's size: how many things it shows, and how big. */
export type Size = 's' | 'm' | 'l'
const SizeOf = createContext<Size>('m')
const useSize = () => useContext(SizeOf)
/** Covers in a row (small: more, smaller; large: fewer, bigger), and songs in a list. */
const TILES: Record<Size, number> = { s: 8, m: 6, l: 4 }
const SONGS: Record<Size, number> = { s: 4, m: 8, l: 12 }
const GIGS: Record<Size, number> = { s: 2, m: 4, l: 8 }
const COLUMNS: Record<Size, string> = {
  s: 'grid-cols-4 sm:grid-cols-6 lg:grid-cols-8',
  m: 'grid-cols-3 sm:grid-cols-4 lg:grid-cols-6',
  l: 'grid-cols-2 sm:grid-cols-3 lg:grid-cols-4',
}
const SIZES: [Size, string, string][] = [
  ['s', 'S', 'Small'],
  ['m', 'M', 'Medium'],
  ['l', 'L', 'Large'],
]

const WIDGETS: Record<string, Widget> = {
  played: { name: 'Recently played', about: 'The albums you played lately', body: (id) => <RecentlyPlayed serverId={id} /> },
  radios: {
    name: 'Your radios',
    about: "Your stations, and Plex's radios for your library",
    body: (id) => <Radios serverId={id} />,
  },
  repeat: { name: 'On repeat', about: 'The songs you keep coming back to (30 days)', body: (id) => <OnRepeat serverId={id} /> },
  artists: { name: "Artists you're into", about: "Who you've played most this month", body: (id) => <TopArtists serverId={id} /> },
  albums: { name: 'Albums in rotation', about: 'The albums you played most this month', body: (id) => <TopAlbums serverId={id} /> },
  rediscover: { name: 'Rediscover', about: "Songs you loved and haven't played for a while", body: (id) => <Rediscover serverId={id} /> },
  added: { name: 'Recently added', about: 'New in your library', body: (id) => <RecentlyAdded serverId={id} /> },
  yearago: { name: 'A year ago', about: 'What you played this week last year', body: (id) => <YearAgo serverId={id} /> },
  gigs: { name: 'Gigs coming up', about: 'Gigs near you by the artists you listen to (from Explore)', body: (id) => <Gigs serverId={id} /> },
}

export function PlayHomePage() {
  const { active, blocker } = useLibraryServer()
  const me = useMe()
  const save = useSetPreferences()
  const [editing, setEditing] = useState(false)
  const [order, setOrder] = useState<string[] | null>(null) // (while editing)
  const [sized, setSized] = useState<Record<string, Size> | null>(null) // (while editing)
  const [resetting, setResetting] = useState(false)
  if (blocker) return blocker
  const serverId = active!.id
  const saved = shownWidgets(me.data?.preferences?.play_home, Object.keys(WIDGETS))
  const shown = order ?? saved
  const sizes = sized ?? me.data?.preferences?.play_home_sizes ?? {}
  const put = (next: string[]) => {
    setOrder(next)
    save.mutate({ play_home: next })
  }
  const resize = (id: string, size: Size) => {
    const next = { ...sizes, [id]: size }
    setSized(next)
    save.mutate({ play_home_sizes: next })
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
                setSized(sizes)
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
      <WidgetList serverId={serverId} shown={shown} sizes={sizes} editing={editing} onChange={put} onResize={resize} />
      {resetting && (
        <Dialog title="Reset your home?" onClose={() => setResetting(false)} panelClassName="w-full max-w-md">
          <div className="space-y-4 text-sm">
            <p>Your widgets go back to the standard set, in the standard order and sizes.</p>
            <div className="flex gap-2">
              <Button
                onClick={() => {
                  setOrder(STANDARD)
                  setSized({})
                  save.mutate({ play_home: null, play_home_sizes: {} })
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

/** The widgets, in order; while editing, each one dragged by its handle (the others making room). */
function WidgetList({
  serverId,
  shown,
  sizes,
  editing,
  onChange,
  onResize,
}: {
  serverId: number
  shown: string[]
  sizes: Record<string, Size>
  editing: boolean
  onChange: (next: string[]) => void
  onResize: (id: string, size: Size) => void
}) {
  const list = useRef<HTMLDivElement>(null)
  const [drag, setDrag] = useState<{ id: string; dy: number } | null>(null)
  const before = useRef(new Map<string, number>())

  // The others slide to their new places (FLIP: where they were, to where they are).
  useLayoutEffect(() => {
    const el = list.current
    if (!el) return
    for (const child of el.children as HTMLCollectionOf<HTMLElement>) {
      const id = child.dataset.widget!
      const was = before.current.get(id)
      const now = child.getBoundingClientRect().top
      if (was !== undefined && Math.abs(was - now) > 1 && id !== drag?.id) {
        child.animate?.([{ transform: `translateY(${was - now}px)` }, { transform: 'none' }], { duration: 220, easing: 'cubic-bezier(.2,.8,.2,1)' })
      }
    }
  }, [shown, drag?.id])
  const remember = () => {
    const map = new Map<string, number>()
    for (const child of (list.current?.children ?? []) as HTMLCollectionOf<HTMLElement>) map.set(child.dataset.widget!, child.getBoundingClientRect().top)
    before.current = map
  }

  const grab = (id: string, e: ReactPointerEvent) => {
    e.preventDefault()
    const startY = e.clientY
    let order = [...shown]
    let base = startY
    setDrag({ id, dy: 0 })
    const move = (ev: PointerEvent) => {
      const el = list.current
      if (!el) return
      // Past the middle of the widget above or below: it swaps places. (By where they lie in the
      // page, offsetTop: the lifted one's own movement isn't counted.)
      const children = [...el.children] as HTMLElement[]
      const at = order.indexOf(id)
      const me = children[at]
      const centre = me.offsetTop + me.offsetHeight / 2 + (ev.clientY - base)
      const above = children[at - 1]
      const below = children[at + 1]
      let to = at
      if (above && centre < above.offsetTop + above.offsetHeight / 2) to = at - 1
      if (below && centre > below.offsetTop + below.offsetHeight / 2) to = at + 1
      if (to !== at) {
        remember()
        const other = to < at ? above! : below!
        // (It now lies where the other one did: measured from there.)
        base += to < at ? other.offsetTop - me.offsetTop : other.offsetTop + other.offsetHeight - (me.offsetTop + me.offsetHeight)
        order = [...order]
        order.splice(at, 1)
        order.splice(to, 0, id)
        onChange(order)
      }
      setDrag({ id, dy: ev.clientY - base })
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      setDrag(null)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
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
    <div ref={list} className="space-y-5">
      {shown.map((id) => {
        const w = WIDGETS[id]
        const lifted = drag?.id === id
        return (
          <section
            key={id}
            data-widget={id}
            aria-label={w.name}
            // Each in its own card (the page was flat without them); dashed while editing.
            className={`relative rounded-2xl border bg-surface p-4 sm:p-5 ${editing ? 'border-dashed border-border' : 'border-border'} ${lifted ? 'z-10 border-solid border-accent shadow-2xl' : ''}`}
            style={lifted ? { transform: `translateY(${drag.dy}px)` } : undefined}
          >
            <div className="mb-3 flex items-center gap-2">
              {editing && (
                <Tooltip content="Drag to move (or arrow keys)">
                  <button
                    type="button"
                    aria-label={`Move ${w.name}`}
                    onPointerDown={(e) => grab(id, e)}
                    onKeyDown={(e) => {
                      if (e.key === 'ArrowUp') moveBy(id, -1)
                      if (e.key === 'ArrowDown') moveBy(id, 1)
                    }}
                    className="flex size-7 cursor-grab touch-none items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text active:cursor-grabbing"
                  >
                    <svg viewBox="0 0 24 24" className="size-4" fill="currentColor" aria-hidden>
                      {[6, 12, 18].flatMap((y) => [9, 15].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.6" />))}
                    </svg>
                  </button>
                </Tooltip>
              )}
              <h2 className="font-display text-xl font-bold tracking-tight">{w.name}</h2>
              {editing && (
                <div className="ml-auto flex rounded-lg bg-surface-2 p-0.5" role="group" aria-label={`${w.name}'s size`}>
                  {SIZES.map(([v, short, long]) => (
                    <Tooltip key={v} content={long}>
                      <button
                        type="button"
                        aria-label={long}
                        aria-pressed={(sizes[id] ?? 'm') === v}
                        onClick={() => onResize(id, v)}
                        className={`h-6 w-7 rounded-md text-xs font-semibold ${(sizes[id] ?? 'm') === v ? 'bg-surface text-text shadow-sm' : 'text-muted hover:text-text'}`}
                      >
                        {short}
                      </button>
                    </Tooltip>
                  ))}
                </div>
              )}
              {editing && (
                <Tooltip content={`Hide ${w.name}`}>
                  <button
                    type="button"
                    aria-label={`Hide ${w.name}`}
                    onClick={() => onChange(shown.filter((x) => x !== id))}
                    className="flex size-7 items-center justify-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
                  >
                    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
                      <path d="M3 3l18 18M10.6 10.6a2 2 0 0 0 2.8 2.8M9.9 5.1A9.8 9.8 0 0 1 12 5c5 0 9 4.5 10 7a12 12 0 0 1-3 4M6.6 6.6A12 12 0 0 0 2 12c1 2.5 5 7 10 7a9.7 9.7 0 0 0 4.2-1" />
                    </svg>
                  </button>
                </Tooltip>
              )}
            </div>
            <div className={editing ? 'pointer-events-none opacity-80' : ''}>
              <SizeOf.Provider value={sizes[id] ?? 'm'}>{w.body(serverId)}</SizeOf.Provider>
            </div>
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

function Row({ children }: { children: ReactNode }) {
  return <ul className={`grid gap-4 ${COLUMNS[useSize()]}`}>{children}</ul>
}
const Empty = ({ text }: { text: string }) => <p className="text-sm text-muted">{text}</p>

function RecentlyPlayed({ serverId }: { serverId: number }) {
  const n = TILES[useSize()]
  const hubs = useQuery({
    queryKey: ['player', serverId, 'hubs'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/player/hubs', { params: { path: { server_id: serverId } } })),
    staleTime: 60_000,
  })
  if (hubs.isPending) return <Spinner />
  if (hubs.isError) return <Notice tone="error">{errorMessage(hubs.error)}</Notice>
  const albums = (hubs.data.find((h) => h.id === 'music.recent.played')?.items ?? []).filter((i) => i.kind === 'album').slice(0, n)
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
  const n = TILES[useSize()]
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
  const n = TILES[useSize()]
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

/** Songs in two columns: a click plays them from there; right click (or …) for the menu. */
function Songs({ serverId, songs, label }: { serverId: number; songs: Song[]; label: string }) {
  const player = usePlayer()
  const nowKey = player.serverId === serverId ? player.items[player.index]?.rating_key : null
  return (
    <ol className="grid gap-x-6 sm:grid-cols-2">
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
  const n = TILES[useSize()]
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
  const n = TILES[useSize()]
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
