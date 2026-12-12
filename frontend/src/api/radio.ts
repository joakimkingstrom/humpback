import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Humpback's own radio stations (Play → Radios) and the radio engine's next songs. */

// (Fields with defaults are optional in the generated types; the server always sends them.)
type Source = Required<Pick<Schemas['StationSource'], 'kind'>> & Schemas['StationSource']
export type StationRules = Required<Schemas['StationRules']>
export type StationSpec = Required<Omit<Schemas['StationSpec'], 'source' | 'dials' | 'own_dials' | 'instrument' | 'without'>> & {
  /** Never plays tracks these are heard in. */
  without?: Schemas['Instrument'][]
  source: Source
  dials: Required<Schemas['Dials']>
  /** The server's own dials that are turned, by slug. */
  own_dials?: Record<string, number>
  /** An instrument radio: only tracks it's heard in. */
  instrument?: Schemas['Instrument'] | null
}
export type RadioStation = StationSpec & {
  id: number
  name: string
  picture: number
  picture_preset: number | null
  picture_colours?: string[] | null
  rules: StationRules
  ready_made: string | null
}
export type RadioStationIn = StationSpec & {
  name: string
  picture: number
  picture_preset: number | null
  picture_colours?: string[] | null
  rules: StationRules
}

/** A station's picture: its name in its playlist image look, drawn by the server (the address
 * changes with what it shows, so a browser keeps it until then). */
// The server draws station pictures 120 to 1000 pixels wide (and refuses anything smaller).
const SMALLEST = 120
export function stationPicture(
  libraryId: number,
  st: Pick<RadioStation, 'id' | 'name' | 'picture' | 'picture_preset' | 'picture_colours'>,
  size = 300,
): string {
  size = Math.max(size, SMALLEST)
  const v = encodeURIComponent(`${st.picture}.${st.picture_preset ?? 'd'}.${(st.picture_colours ?? []).join('')}.${st.name}`)
  return `/api/libraries/${libraryId}/radio/stations/${st.id}/picture?size=${size}&v=${v}`
}
export type RadioSong = Schemas['RadioSong']

export const radioKeys = { stations: (libraryId: number) => ['servers', libraryId, 'radio', 'stations'] as const }

export function useRadioStations(libraryId: number | null) {
  return useQuery({
    queryKey: radioKeys.stations(libraryId ?? 0),
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/radio/stations', { params: { path: { library_id: libraryId! } } })) as Promise<
        RadioStation[]
      >,
    enabled: libraryId !== null && libraryId > 0,
    staleTime: 5 * 60_000,
  })
}

export function createStation(libraryId: number, body: RadioStationIn): Promise<RadioStation> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/radio/stations', { params: { path: { library_id: libraryId } }, body }),
  ) as Promise<RadioStation>
}

export function updateStation(libraryId: number, id: number, body: RadioStationIn): Promise<RadioStation> {
  return unwrap(
    api.PUT('/api/libraries/{library_id}/radio/stations/{station_id}', {
      params: { path: { library_id: libraryId, station_id: id } },
      body,
    }),
  ) as Promise<RadioStation>
}

export function deleteStation(libraryId: number, id: number): Promise<void> {
  return unwrap(
    api.DELETE('/api/libraries/{library_id}/radio/stations/{station_id}', { params: { path: { library_id: libraryId, station_id: id } } }),
  ).then(() => undefined)
}

export function fetchRadioNext(
  libraryId: number,
  station: StationSpec,
  history: number[],
  count: number,
  elapsedS: number,
): Promise<RadioSong[]> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/radio/next', {
      params: { path: { library_id: libraryId } },
      body: { station, history: history.slice(-500), count, elapsed_s: Math.max(0, Math.round(elapsedS)) },
    }),
  ).then((r) => r.songs)
}

export type GuestDj = Schemas['GuestDjIn']['dj']

/** A DJ on what's playing (not a station): its tracks to go right after `after` (one of yours
 * that just started), on the way to `next` (the next of yours). `close`: the bridge put none in
 * because the two already sound close enough (not because it found nothing). */
export function fetchGuestDj(libraryId: number, body: Schemas['GuestDjIn']): Promise<{ songs: RadioSong[]; close: boolean }> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/radio/dj', {
      params: { path: { library_id: libraryId } },
      body: { ...body, avoid: body.avoid?.slice(-2000) },
    }),
  ).then((r) => ({ songs: r.songs, close: r.close ?? false }))
}

/** Just what the engine needs of a station (a saved one, a draft, or one with its dials turned). */
export function specOf(s: StationSpec): StationSpec {
  return {
    source: s.source,
    dj: s.dj,
    left_out: s.left_out,
    dials: s.dials,
    own_dials: s.own_dials ?? {},
    instrument: s.instrument ?? null,
    without: s.without ?? [],
  }
}
