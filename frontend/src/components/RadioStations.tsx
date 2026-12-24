import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { orderStations, radioKeys, stationPicture, useRadioStations, type RadioStation } from '../api/radio'
import { useDragOrder } from '../dragOrder'
import { usePlayer } from '../player/engine'
import { startStation } from '../player/playingOn'
import { stationLine } from '../player/stations'
import { Tooltip } from './Tooltip'
import { Spinner } from './ui'

/** Your stations (Humpback's own radio), as tiles: a click plays, the pencil edits, and they
 * can be dragged into another order (held first on a touch screen; Alt + ← / → from the
 * keyboard). */
export function YourStations({ libraryId, large = false }: { libraryId: number; large?: boolean }) {
  const stations = useRadioStations(libraryId)
  const queryClient = useQueryClient()
  const list = stations.data ?? []
  const byId = new Map(list.map((st) => [st.id, st]))
  const drag = useDragOrder(
    list.map((st) => st.id),
    (ids) => {
      // In the new order at once (the sidebar and Play's home too), then kept.
      const key = radioKeys.stations(libraryId)
      queryClient.setQueryData<RadioStation[]>(key, (old) => (old ? ids.map((id) => old.find((s) => s.id === id)!).filter(Boolean) : old))
      orderStations(libraryId, ids).catch(() => queryClient.invalidateQueries({ queryKey: key }))
    },
  )
  if (stations.isPending) return <Spinner />
  return (
    <ul
      {...drag.list}
      className={`relative grid select-none gap-4 ${large ? 'grid-cols-[repeat(auto-fill,minmax(11rem,1fr))]' : 'grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))]'}`}
    >
      {drag.shown.map((id) => {
        const st = byId.get(id)
        return (
          st && (
            <li key={id} {...drag.item(id)} className="drag-item">
              <StationTile libraryId={libraryId} station={st} />
            </li>
          )
        )
      })}
    </ul>
  )
}

export function StationTile({ libraryId, station: st }: { libraryId: number; station: RadioStation }) {
  const navigate = useNavigate()
  const player = usePlayer()
  const playing = player.station?.id === st.id && player.status !== 'idle'
  return (
    <div className="group relative">
      {/* Its picture plays it (its name's on it); below, as an album's, its name and what it is. */}
      <button
        type="button"
        onClick={() => void startStation(libraryId, { id: st.id, name: st.name, spec: st, rules: st.rules })}
        aria-label={`Play ${st.name}`}
        data-click="play"
        className="pop-art relative block aspect-square w-full overflow-hidden rounded-xl bg-surface-2 text-left text-white shadow"
      >
        <img src={stationPicture(libraryId, st, 400)} alt="" className="absolute inset-0 size-full object-cover" draggable={false} />
        <span className="absolute bottom-3 right-3 flex size-10 items-center justify-center rounded-full bg-accent text-on-accent opacity-0 shadow-lg transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
          <svg viewBox="0 0 12 12" className="ml-0.5 size-3.5" aria-hidden>
            <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
          </svg>
        </span>
      </button>
      <span className="mt-2 block truncate text-sm font-medium">{st.name}</span>
      <span className={`block truncate text-xs ${playing ? 'text-accent' : 'text-muted'}`}>{playing ? 'Playing' : stationLine(st)}</span>
      <Tooltip content="Edit the station" className="absolute right-2 top-2">
        <button
          type="button"
          aria-label={`Edit ${st.name}`}
          onClick={() => navigate(`/play/radios/${st.id}`)}
          className="flex size-8 items-center justify-center rounded-full bg-black/40 text-white/90 opacity-0 backdrop-blur transition-opacity hover:bg-black/60 group-hover:opacity-100 focus-visible:opacity-100"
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
            <path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4" />
          </svg>
        </button>
      </Tooltip>
    </div>
  )
}
