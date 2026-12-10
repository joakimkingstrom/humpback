import { PlexOnly } from '../components/PlexOnly'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { imageUrl } from '../api/library'
import { fetchStations, type Station } from '../api/player'
import { Notice, Spinner } from '../components/ui'
import { useLibraryServer } from '../components/useLibraryServer'
import { Tooltip } from '../components/Tooltip'
import { start, usePlayer } from '../player/engine'
import { useMenuOpeners } from '../player/quickMenu'
import { MoreButton } from '../components/QuickMenu'
import { YourStations } from '../components/RadioStations'
import { NewButton } from '../components/NewButton'

/** Play mode's radios: the stations Plex offers for the library. */
export function PlayRadiosPage() {
  const { active, blocker } = useLibraryServer()
  if (blocker) return blocker
  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between gap-4">
        <h1 className="font-display text-3xl font-bold tracking-tight">Radios</h1>
        <NewButton to="/play/radios/new" label="New station" />
      </div>
      <section className="space-y-3">
        <h2 className="font-display text-lg font-semibold">Your stations</h2>
        <p className="max-w-2xl text-sm text-muted">
          Humpback's own radio: where it plays from, a DJ, what it leaves out, and which way it leans. Turn the dials while it plays (the DJ
          button).
        </p>
        {/* (One way to make a station: the button at the top.) */}
        <YourStations serverId={active!.id} large />
      </section>
      <PlexOnly>
        <section className="space-y-3">
          <h2 className="font-display text-lg font-semibold">Plex's own</h2>
          <Stations serverId={active!.id} large />
        </section>
      </PlexOnly>
    </div>
  )
}

export const RADIO_COLOURS = ['#3987e5', '#d95926', '#199e70', '#c98500', '#8b5cf6', '#e24a8d']

/** The radios Plex offers for the library. */
export function usePlexStations(serverId: number) {
  return useQuery({ queryKey: ['player', serverId, 'stations'], queryFn: () => fetchStations(serverId), staleTime: 10 * 60_000 })
}

function Stations({ serverId, large = false }: { serverId: number; large?: boolean }) {
  const stations = usePlexStations(serverId)
  const player = usePlayer()
  if (stations.isPending) return <Spinner />
  if (stations.isError) return <Notice tone="error">{errorMessage(stations.error)}</Notice>
  if (!stations.data.length)
    return <p className="text-sm text-muted">No radios for this library (with Plex, they need Plex Pass and its sonic analysis).</p>
  return (
    <ul
      className={`grid gap-4 ${large ? 'grid-cols-[repeat(auto-fill,minmax(11rem,1fr))]' : 'grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))]'}`}
    >
      {stations.data.map((s, i) => (
        <li key={s.station}>
          <RadioTile
            serverId={serverId}
            station={s}
            colour={RADIO_COLOURS[i % RADIO_COLOURS.length]}
            playing={player.label === s.title && player.status !== 'idle'}
          />
        </li>
      ))}
    </ul>
  )
}

export function RadioTile({
  serverId,
  station,
  colour,
  playing,
}: {
  serverId: number
  station: Station
  colour: string
  playing: boolean
}) {
  const menu = useMenuOpeners({ kind: 'station', serverId, station: station.station, title: station.title })
  return (
    <div className="group relative" {...menu.props}>
      <button
        type="button"
        onClick={(e) => menu.tapped(e) || void start(serverId, { kind: 'station', station: station.station }, station.title)}
        data-click="play"
        className="pop-art relative flex aspect-square w-full flex-col justify-end overflow-hidden rounded-xl p-3 text-left text-white shadow"
        style={{ background: `radial-gradient(120% 90% at 20% 10%, ${colour}, #111 85%)` }}
        aria-label={`Play ${station.title}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="absolute right-3 top-3 size-6 opacity-80"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          aria-hidden
        >
          <circle cx="12" cy="12" r="2" />
          <path d="M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4M19 5a10 10 0 0 1 0 14M5 19A10 10 0 0 1 5 5" />
        </svg>
        <span className="font-display text-lg font-bold leading-tight">{station.title.replace(/ Radio$/, '')}</span>
        {!menu.twoTap && (
          <span className="absolute bottom-3 right-3 flex size-10 items-center justify-center rounded-full bg-accent text-on-accent opacity-0 shadow-lg transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
            <svg viewBox="0 0 12 12" className="ml-0.5 size-3.5" aria-hidden>
              <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
            </svg>
          </span>
        )}
      </button>
      {/* Below, as an album's: its name and what it is. */}
      <span className="mt-2 block truncate text-sm font-medium">{station.title}</span>
      <span className={`block truncate text-xs ${playing ? 'text-accent' : 'text-muted'}`}>{playing ? 'Playing' : 'Plex radio'}</span>
    </div>
  )
}

export function AlbumTile({
  serverId,
  album: a,
}: {
  serverId: number
  album: { rating_key: number; title: string; thumb: string | null; artist_title: string | null; artist_rating_key: number | null }
}) {
  const target = {
    kind: 'album' as const,
    serverId,
    key: a.rating_key,
    title: a.title,
    artist: a.artist_title,
    artistKey: a.artist_rating_key,
    thumb: a.thumb,
  }
  const menu = useMenuOpeners(target)
  return (
    <li className="group relative min-w-0" {...menu.props}>
      <Link to={`/library/albums/${a.rating_key}`} className="block" onClick={(e) => menu.tapped(e)}>
        <img
          src={imageUrl(serverId, a.thumb, 300) ?? undefined}
          alt=""
          className="aspect-square w-full rounded-lg bg-surface-2 object-cover shadow"
          loading="lazy"
        />
        <span className="mt-2 block truncate text-sm font-medium">{a.title}</span>
        <span className="block truncate text-xs text-muted">{a.artist_title}</span>
      </Link>
      {!menu.twoTap && (
        <div className="absolute inset-x-2 top-[calc(100%-4.75rem)] flex items-center justify-between opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
          <span className="rounded-full bg-black/55 text-white [&>button]:text-white">
            <MoreButton target={target} />
          </span>
          <Tooltip content="Play">
            <button
              type="button"
              aria-label={`Play ${a.title}`}
              onClick={() => void start(serverId, { kind: 'album', key: a.rating_key }, a.title)}
              className="flex size-10 items-center justify-center rounded-full bg-accent text-on-accent shadow-lg hover:bg-accent-strong"
            >
              <svg viewBox="0 0 12 12" className="ml-0.5 size-3.5" aria-hidden>
                <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
              </svg>
            </button>
          </Tooltip>
        </div>
      )}
    </li>
  )
}
