import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { imageUrl, useActiveServer } from '../api/library'
import { fetchStations } from '../api/player'
import { usePlaylists, type Playlist } from '../api/playlists'
import { useRadioStations, type RadioStation } from '../api/radio'
import { deleteSession, sessionKeys, useSavedSessions, type SavedSession } from '../api/sessions'
import { showError, start, startStation, usePlayer } from '../player/engine'
import { usePins, type Pin } from '../player/pins'
import { stationColour } from '../player/stations'
import { useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { resumeSaved, sessionKind, sessionStamp } from '../player/sessions'
import { errorMessage } from '../api/client'
import { MoreButton } from './QuickMenu'
import { Tooltip } from './Tooltip'

/**
 * Play mode's sidebar (a Player setting, each person's own): the sessions saved for later,
 * what's pinned, the radios and the playlists. Narrowed ("the rail"), it's pictures only.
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
  const sessions = useSavedSessions(serverId)
  const stations = useQuery({ queryKey: ['player', serverId, 'stations'], queryFn: () => fetchStations(serverId), staleTime: 10 * 60_000 })
  const playlists = usePlaylists(serverId)
  const inPlex = (playlists.data ?? []).filter((p) => p.plex_playlist_key !== null)

  const station = (key: string, title: string, i: number): Entry => {
    const play = () => void start(serverId, { kind: 'station', station: key, max_degrees: 2 }, title)
    return { id: `station:${key}`, title, subtitle: 'Radio', pic: null, colour: RADIO_COLOURS[i % RADIO_COLOURS.length], play, open: play, menu: { kind: 'station', serverId, station: key, title } }
  }
  const ours = useRadioStations(serverId).data ?? []
  const radio = (st: RadioStation): Entry => ({
    id: `radio:${st.id}`,
    title: st.name,
    subtitle: 'Your station',
    pic: null,
    colour: stationColour(st.picture),
    play: () => void startStation(serverId, { id: st.id, name: st.name, spec: st, rules: st.rules }),
    open: () => navigate(`/play/radios/${st.id}`),
    menu: { kind: 'radio', serverId, station: st, title: st.name },
  })
  const playlist = (id: number, title: string, thumb: string | null): Entry => {
    const p = inPlex.find((x) => x.id === id)
    const plexKey = p?.plex_playlist_key ?? null
    const play = () => (plexKey !== null ? void start(serverId, { kind: 'playlist', key: plexKey }, title) : showError(`${title} isn't in Plex yet.`))
    return { id: `playlist:${id}`, title, subtitle: 'Playlist', pic: picture(serverId, thumb), play, open: play, menu: { kind: 'playlist', serverId, id, plexKey, title, thumb } }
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
        return playlist(key, p.title, p.thumb ?? null)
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
      {(sessions.data?.length ?? 0) > 0 &&
        section(
          'sessions',
          'Sessions',
          sessions.data!.map((s) => <SessionRow key={s.id} serverId={serverId} saved={s} rail={ui.rail} />),
        )}
      {section(
        'pinned',
        'Pinned',
        pins.length
          ? pins.map((p, i) => {
              const entry = pinned(p, i)
              return entry && <Item key={`${p.kind}:${p.key}`} entry={entry} rail={ui.rail} />
            })
          : empty('Pin artists, albums, playlists and radios from their menus.'),
      )}
      {section(
        'radios',
        'Your radios',
        ours.length || stations.data?.length ? (
          <>
            {ours.map((st) => (
              <Item key={`radio:${st.id}`} entry={radio(st)} rail={ui.rail} />
            ))}
            {stations.data?.map((s, i) => <Item key={s.station} entry={station(s.station, s.title, i)} rail={ui.rail} />)}
          </>
        ) : (
          empty(stations.isPending ? '' : 'Plex has no radios for this library.')
        ),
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
          className={`flex w-full min-w-0 items-center gap-2.5 px-1.5 py-1.5 text-left disabled:opacity-60 ${rail ? 'justify-center' : ''}`}
        >
          <span className="flex size-[34px] shrink-0 items-center justify-center rounded-[5px] bg-surface-2 text-muted">
            <Icon d="M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z" className="size-4" />
          </span>
          {!rail && <span className="truncate text-[13px] font-medium tabular-nums">{stamp}</span>}
        </button>
      </Tooltip>
      {!rail && (
        <Tooltip content="Forget this session">
          <button
            type="button"
            aria-label={`Forget the session from ${stamp}`}
            onClick={() => void forget()}
            className="mr-1 flex size-7 items-center justify-center rounded-full text-muted opacity-0 transition-opacity hover:bg-bg hover:text-text group-hover:opacity-100 focus-visible:opacity-100"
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
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  )
}
