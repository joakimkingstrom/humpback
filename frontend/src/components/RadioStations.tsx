import { Link, useNavigate } from 'react-router'
import { stationPicture, useRadioStations, type RadioStation } from '../api/radio'
import { startStation, usePlayer } from '../player/engine'
import { stationLine } from '../player/stations'
import { Tooltip } from './Tooltip'
import { Spinner } from './ui'

/** Your stations (Plekstender's own radio), as tiles: a click plays, the pencil edits. */
export function YourStations({ serverId, large = false, add = false }: { serverId: number; large?: boolean; add?: boolean }) {
  const stations = useRadioStations(serverId)
  if (stations.isPending) return <Spinner />
  const list = stations.data ?? []
  return (
    <ul className={`grid gap-4 ${large ? 'grid-cols-2 sm:grid-cols-3 lg:grid-cols-4' : 'grid-cols-2 sm:grid-cols-4 lg:grid-cols-6'}`}>
      {list.map((st) => (
        <li key={st.id}>
          <StationTile serverId={serverId} station={st} />
        </li>
      ))}
      {add && (
        <li>
          <Link
            to="/play/radios/new"
            className="flex aspect-square w-full flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border text-sm font-medium text-muted hover:border-muted hover:text-text"
          >
            <span aria-hidden className="text-2xl leading-none">
              +
            </span>
            New station
          </Link>
        </li>
      )}
    </ul>
  )
}

export function StationTile({ serverId, station: st }: { serverId: number; station: RadioStation }) {
  const navigate = useNavigate()
  const player = usePlayer()
  const playing = player.station?.id === st.id && player.status !== 'idle'
  return (
    <div className="group relative">
      <button
        type="button"
        onClick={() => void startStation(serverId, { id: st.id, name: st.name, spec: st, rules: st.rules })}
        aria-label={`Play ${st.name}`}
        className="relative flex aspect-square w-full flex-col justify-end overflow-hidden rounded-xl bg-surface-2 text-left text-white shadow transition-transform hover:-translate-y-0.5"
      >
        {/* (Its name is on its picture.) */}
        <img src={stationPicture(serverId, st, 400)} alt="" className="absolute inset-0 size-full object-cover" draggable={false} />
        <span className="relative truncate bg-gradient-to-t from-black/70 to-transparent px-3 pb-2.5 pt-6 text-xs">{playing ? 'Playing' : stationLine(st)}</span>
        <span className="absolute bottom-3 right-3 flex size-10 items-center justify-center rounded-full bg-accent text-on-accent opacity-0 shadow-lg transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
          <svg viewBox="0 0 12 12" className="ml-0.5 size-3.5" aria-hidden>
            <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
          </svg>
        </span>
      </button>
      <Tooltip content="Edit the station" className="absolute right-2 top-2">
        <button
          type="button"
          aria-label={`Edit ${st.name}`}
          onClick={() => navigate(`/play/radios/${st.id}`)}
          className="flex size-8 items-center justify-center rounded-full bg-black/40 text-white/90 opacity-0 backdrop-blur transition-opacity hover:bg-black/60 group-hover:opacity-100 focus-visible:opacity-100"
        >
          <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
          </svg>
        </button>
      </Tooltip>
    </div>
  )
}
