import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { imageUrl, useActiveServer } from '../api/library'
import { fetchStations } from '../api/player'
import { usePlaylists, type Playlist } from '../api/playlists'
import { showError, start, usePlayer } from '../player/engine'
import { usePins, type Pin } from '../player/pins'
import { useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { MoreButton } from './QuickMenu'
import { Tooltip } from './Tooltip'

/**
 * Play mode's sidebar (a Player setting, each person's own): what's pinned, the radios and
 * the playlists. Narrowed ("the rail"), it's pictures only.
 * Narrow or wide, and which sections are folded, is kept per browser.
 */

const UI_KEY = 'plekstender-play-sidebar'
type Ui = { rail: boolean; shut: Record<string, boolean> }

function loadUi(): Ui {
  try {
    return { rail: false, shut: {}, ...(JSON.parse(localStorage.getItem(UI_KEY) ?? '{}') as Partial<Ui>) }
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

export function PlaySidebar() {
  const { active } = useActiveServer()
  const [ui, setUiState] = useState(loadUi)
  const setUi = (next: Ui) => {
    setUiState(next)
    localStorage.setItem(UI_KEY, JSON.stringify(next))
  }
  if (!active || !active.music_section_keys.length) return null
  return (
    <aside
      aria-label="Sidebar"
      className={`sticky top-14 hidden h-[calc(100dvh-3.5rem)] self-start shrink-0 overflow-y-auto overflow-x-hidden border-r border-border px-2.5 pb-28 pt-2.5 transition-[width] duration-300 md:block ${ui.rail ? 'w-[66px]' : 'w-60'}`}
    >
      <div className={`mb-0.5 flex ${ui.rail ? 'justify-center' : 'justify-end'}`}>
        <Tooltip content={ui.rail ? 'Widen the sidebar' : 'Narrow the sidebar'}>
          <button
            type="button"
            aria-label={ui.rail ? 'Widen the sidebar' : 'Narrow the sidebar'}
            onClick={() => setUi({ ...ui, rail: !ui.rail })}
            className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
          >
            <Icon d="M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9 4v16" />
          </button>
        </Tooltip>
      </div>
      <Sidebar serverId={active.id} ui={ui} setUi={setUi} />
    </aside>
  )
}

function Sidebar({ serverId, ui, setUi }: { serverId: number; ui: Ui; setUi: (ui: Ui) => void }) {
  const navigate = useNavigate()
  const { pins } = usePins()
  const stations = useQuery({ queryKey: ['player', serverId, 'stations'], queryFn: () => fetchStations(serverId), staleTime: 10 * 60_000 })
  const playlists = usePlaylists(serverId)
  const inPlex = (playlists.data ?? []).filter((p) => p.plex_playlist_key !== null)

  const station = (key: string, title: string, i: number): Entry => {
    const play = () => void start(serverId, { kind: 'station', station: key, max_degrees: 2 }, title)
    return { id: `station:${key}`, title, subtitle: 'Radio', pic: null, colour: RADIO_COLOURS[i % RADIO_COLOURS.length], play, open: play, menu: { kind: 'station', serverId, station: key, title } }
  }
  const playlist = (id: number, title: string, thumb: string | null): Entry => {
    const p = inPlex.find((x) => x.id === id)
    const plexKey = p?.plex_playlist_key ?? null
    const play = () => (plexKey !== null ? void start(serverId, { kind: 'playlist', key: plexKey }, title) : showError(`${title} isn't in Plex yet.`))
    return { id: `playlist:${id}`, title, subtitle: 'Playlist', pic: picture(serverId, thumb), play, open: play, menu: { kind: 'playlist', serverId, id, plexKey, title, thumb } }
  }
  const pinned = (p: Pin, i: number): Entry => {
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
        return playlist(key, p.title, p.thumb ?? null)
      default: {
        // (The same colour as in "Your radios".)
        const at = stations.data?.findIndex((x) => x.station === p.key) ?? -1
        return station(p.key, p.title, at >= 0 ? at : i)
      }
    }
  }

  const section = (key: string, title: string, body: ReactNode) => {
    const shut = Boolean(ui.shut[key])
    return (
      <section key={key} aria-label={title}>
        <div className={`mt-2.5 flex items-center ${ui.rail ? 'mt-2 border-t border-border pt-1.5' : ''}`}>
          <Tooltip content={ui.rail ? title : null} className="flex-1">
            <button
              type="button"
              aria-expanded={!shut}
              aria-label={ui.rail ? title : undefined}
              onClick={() => setUi({ ...ui, shut: { ...ui.shut, [key]: !shut } })}
              className={`flex w-full items-center gap-1 rounded-md px-1.5 py-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-muted hover:text-text ${ui.rail ? 'justify-center' : ''}`}
            >
              <Icon d="m6 9 6 6 6-6" className={`size-3.5 transition-transform ${shut ? '-rotate-90' : ''}`} />
              {!ui.rail && <span className="truncate">{title}</span>}
            </button>
          </Tooltip>
        </div>
        {!shut && <div className="grid gap-px">{body}</div>}
      </section>
    )
  }
  const empty = (text: string) => !ui.rail && <p className="px-2 pb-2 pt-1 text-xs text-muted">{text}</p>

  return (
    <>
      {section('pinned', 'Pinned', pins.length ? pins.map((p, i) => <Item key={`${p.kind}:${p.key}`} entry={pinned(p, i)} rail={ui.rail} />) : empty('Pin artists, albums, playlists and radios from their menus.'))}
      {section(
        'radios',
        'Your radios',
        stations.data?.length ? stations.data.map((s, i) => <Item key={s.station} entry={station(s.station, s.title, i)} rail={ui.rail} />) : empty(stations.isPending ? '' : 'Plex has no radios for this library.'),
      )}
      {section(
        'playlists',
        'Playlists',
        inPlex.length ? inPlex.map((p) => <Item key={p.id} entry={playlist(p.id, p.name, playlistPicture(serverId, p))} rail={ui.rail} />) : empty(playlists.isPending ? '' : 'No playlists in Plex yet.'),
      )}
    </>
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

function Item({ entry: e, rail }: { entry: Entry; rail: boolean }) {
  const menu = useMenuOpeners(e.menu)
  const player = usePlayer()
  const playing = player.status !== 'idle' && player.label === e.title
  const shape = e.round ? 'rounded-full' : 'rounded-[5px]'
  const pic = (
    <span className={`relative block size-[34px] shrink-0 ${rail && playing ? `outline-2 outline-offset-2 outline-accent ${shape}` : ''}`}>
      {e.pic ? (
        <img src={e.pic} alt="" loading="lazy" className={`size-full object-cover ${shape}`} />
      ) : (
        <span className={`flex size-full items-center justify-center text-white ${shape}`} style={{ background: e.colour ? `radial-gradient(120% 90% at 20% 10%, ${e.colour}, #111 85%)` : 'var(--color-surface-2)' }}>
          <Icon d={e.colour ? 'M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4' : 'M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z'} className="size-4" />
        </span>
      )}
    </span>
  )
  if (rail)
    return (
      <Tooltip content={e.title} className="justify-center py-1">
        <button type="button" aria-label={e.title} onContextMenu={menu.onContextMenu} onClick={(ev) => menu.tapped(ev) || e.open()} className="rounded-md">
          {pic}
        </button>
      </Tooltip>
    )
  return (
    <div className="group relative flex min-w-0 items-center gap-2.5 rounded-lg px-1.5 py-1 hover:bg-surface-2" onContextMenu={menu.onContextMenu}>
      <span className="relative">
        {pic}
        {!menu.twoTap && (
          <button
            type="button"
            aria-label={`Play ${e.title}`}
            onClick={e.play}
            className={`absolute inset-0 flex items-center justify-center bg-black/50 text-white opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 ${e.round ? 'rounded-full' : 'rounded-[5px]'}`}
          >
            <svg viewBox="0 0 12 12" className="ml-0.5 size-3" aria-hidden>
              <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
            </svg>
          </button>
        )}
      </span>
      <button type="button" onClick={(ev) => menu.tapped(ev) || e.open()} className="min-w-0 flex-1 text-left">
        <span className={`block truncate text-[13px] font-medium ${playing ? 'text-accent' : ''}`}>{e.title}</span>
        {e.subtitle && <span className="block truncate text-[11.5px] text-muted">{e.subtitle}</span>}
      </button>
      <span className="opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
        <MoreButton target={e.menu} className="size-7" />
      </span>
    </div>
  )
}

function Icon({ d, className = 'size-[18px]' }: { d: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  )
}
