import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api, unwrap } from './client'

export type WordKind = 'artist' | 'album' | 'track'

const keys = {
  all: (libraryId: number) => ['servers', libraryId, 'library', 'stats'] as const,
}

/** Totals, growth over time and albums per decade. */
export function useLibraryStats(libraryId: number) {
  return useQuery({
    queryKey: keys.all(libraryId),
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/stats', { params: { path: { library_id: libraryId } } })),
  })
}

/** A decade's albums by year, or a year's by month (with its albums). */
export function useReleased(libraryId: number, at: { decade: number } | { year: number } | null) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'released', at],
    enabled: at !== null,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/stats/released', {
          params: { path: { library_id: libraryId }, query: at! },
        }),
      ),
  })
}

export function useWords(libraryId: number, kind: WordKind) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'words', kind],
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/stats/words', {
          params: { path: { library_id: libraryId }, query: { kind, limit: 100 } },
        }),
      ),
  })
}

/** Artists per country (the library's country, else MusicBrainz's). */
export function useArtistCountries(libraryId: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'countries'],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/stats/countries', { params: { path: { library_id: libraryId } } })),
  })
}

export function useCountryArtists(libraryId: number, code: string | null) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'countries', code],
    enabled: code !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/stats/countries/{code}', {
          params: { path: { library_id: libraryId, code: code! } },
        }),
      ),
  })
}

export type ColourName = 'red' | 'orange' | 'yellow' | 'green' | 'teal' | 'blue' | 'purple' | 'pink' | 'white' | 'grey' | 'black'

/** Covers' main colours by family, and a spectrum strip. */
export function useColours(libraryId: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'colours'],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/stats/colours', { params: { path: { library_id: libraryId } } })),
  })
}

export function useColourFamily(libraryId: number, name: ColourName | null) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'colours', name],
    enabled: name !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/stats/colours/{name}', {
          params: { path: { library_id: libraryId, name: name! } },
        }),
      ),
  })
}

/** The library's songs by type of file (extension), most first. */
export function useFileTypes(libraryId: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'file-types'],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/stats/file-types', { params: { path: { library_id: libraryId } } })),
  })
}

/** The library's tracks by the lyrics in their files, and how many more LRCLIB found. */
export function useLyricsStats(libraryId: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'lyrics'],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/stats/lyrics', { params: { path: { library_id: libraryId } } })),
  })
}

/** The library's songs seen live (from the gigs' setlists), and the artists with the highest share. */
export function useSeenLive(libraryId: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'seen-live'],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/stats/seen-live', { params: { path: { library_id: libraryId } } })),
  })
}

/** Cover songs in the library: who has the most covers, who's covered most, and the songs with the most covers. */
export function useCoverStats(libraryId: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'cover-stats'],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/stats/covers', { params: { path: { library_id: libraryId } } })),
  })
}
