import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** The viewer's IANA time zone, so days and hours in stats are local. */
export function localTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

export type TopBy = 'listens' | 'time'

export function useStatsOverview(range: string, libraryId: number | null, by: TopBy = 'listens') {
  const tz = localTimeZone()
  return useQuery({
    queryKey: ['listens', 'stats', 'overview', range, tz, libraryId, by],
    queryFn: () =>
      unwrap(
        api.GET('/api/stats/overview', {
          params: { query: { range, tz, by, ...(libraryId !== null ? { library_id: libraryId } : {}) } },
        }),
      ),
    placeholderData: keepPreviousData,
  })
}

export function useStatsActivity(range: string) {
  const tz = localTimeZone()
  return useQuery({
    queryKey: ['listens', 'stats', 'activity', range, tz],
    queryFn: () => unwrap(api.GET('/api/stats/activity', { params: { query: { range, tz } } })),
    placeholderData: keepPreviousData,
  })
}

export type SkipKind = 'track' | 'artist'

export function useSkips(libraryId: number | null, range: string, kind: SkipKind) {
  const tz = localTimeZone()
  return useQuery({
    queryKey: ['listens', 'stats', 'skips', libraryId, range, tz, kind],
    enabled: libraryId !== null,
    queryFn: () => unwrap(api.GET('/api/stats/skips', { params: { query: { library_id: libraryId!, range, tz, kind } } })),
    placeholderData: keepPreviousData,
  })
}

export function useSkipRate(libraryId: number | null, range: string) {
  const tz = localTimeZone()
  return useQuery({
    queryKey: ['listens', 'stats', 'skip-rate', libraryId, range, tz],
    enabled: libraryId !== null,
    queryFn: () => unwrap(api.GET('/api/stats/skip-rate', { params: { query: { library_id: libraryId!, range, tz } } })),
    placeholderData: keepPreviousData,
  })
}

/** What you played on today's date in earlier years. */
export function useOnThisDay(libraryId: number | null) {
  const tz = localTimeZone()
  return useQuery({
    queryKey: ['listens', 'stats', 'on-this-day', libraryId, tz],
    queryFn: () =>
      unwrap(
        api.GET('/api/stats/on-this-day', {
          params: { query: { tz, ...(libraryId !== null ? { library_id: libraryId } : {}) } },
        }),
      ),
  })
}

export type TasteKind = 'genre' | 'style' | 'mood'

/** Genres (or styles, or moods) and release decades per year you listened. */
export function useTaste(libraryId: number | null, kind: TasteKind = 'genre') {
  const tz = localTimeZone()
  return useQuery({
    queryKey: ['listens', 'stats', 'taste', libraryId, tz, kind],
    enabled: libraryId !== null,
    queryFn: () => unwrap(api.GET('/api/stats/taste', { params: { query: { library_id: libraryId!, tz, kind } } })),
    placeholderData: keepPreviousData,
  })
}

/** Songs whose ratings and plays disagree. Under the library key (libraryKeys.library, not
 * imported: library.ts imports this file), so rating one refreshes it. */
export function useRediscover(libraryId: number, includeHidden = false) {
  return useQuery({
    queryKey: ['servers', libraryId, 'library', 'rediscover', includeHidden],
    queryFn: () =>
      unwrap(api.GET('/api/stats/rediscover', { params: { query: { library_id: libraryId, include_hidden: includeHidden } } })),
    placeholderData: keepPreviousData,
  })
}

/** Hide a song from Rediscover (and the forgotten favourites playlist), or show it again. */
export function useHideSong(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ ratingKey, hide }: { ratingKey: number; hide: boolean }) => {
      const params = { path: { rating_key: ratingKey }, query: { library_id: libraryId } }
      return unwrap(
        hide
          ? api.PUT('/api/stats/rediscover/hidden/{rating_key}', { params })
          : api.DELETE('/api/stats/rediscover/hidden/{rating_key}', { params }),
      )
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['servers', libraryId, 'library', 'rediscover'] }),
  })
}

/** An area of the listens map: the whole world, a continent or a country. */
export type MapArea =
  { level: 'world' } | { level: 'continent'; continent: string } | { level: 'country'; continent: string | null; country: string }

export function usePlaces(range: string) {
  const tz = localTimeZone()
  return useQuery({
    queryKey: ['listens', 'stats', 'places', range, tz],
    queryFn: () => unwrap(api.GET('/api/stats/places', { params: { query: { range, tz } } })),
    placeholderData: keepPreviousData,
  })
}

export function usePlaceDetail(range: string, area: MapArea, libraryId: number | null) {
  const tz = localTimeZone()
  const continent = area.level === 'continent' ? area.continent : undefined
  const country = area.level === 'country' ? area.country : undefined
  return useQuery({
    queryKey: ['listens', 'stats', 'places', range, tz, continent ?? null, country ?? null, libraryId],
    queryFn: () =>
      unwrap(
        api.GET('/api/stats/places/detail', {
          params: { query: { range, tz, continent, country, ...(libraryId !== null ? { library_id: libraryId } : {}) } },
        }),
      ),
    placeholderData: keepPreviousData,
  })
}

/** Heard so far: the library's songs you've played, each once. */
export function useHeardSoFar(libraryId: number) {
  return useQuery({
    queryKey: ['servers', libraryId, 'library', 'heard'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/library/heard', { params: { path: { library_id: libraryId } } })),
    staleTime: 10 * 60_000,
  })
}

/** The artists you've listened to most (scrobbles included) who aren't in the library. */
export function useScrobbledMissing(libraryId: number | null, limit = 30) {
  return useQuery({
    queryKey: ['listens', 'stats', 'missing-artists', libraryId, limit],
    enabled: libraryId !== null,
    queryFn: () => unwrap(api.GET('/api/stats/missing-artists', { params: { query: { library_id: libraryId!, limit } } })),
    staleTime: 10 * 60_000,
  })
}

/** The artists hidden from Scrobbled, not in your library, and the ones linked to a library one. */
export function useScrobbledChoices(enabled = true) {
  return useQuery({
    queryKey: ['listens', 'stats', 'missing-artists', 'choices'],
    enabled,
    queryFn: () => unwrap(api.GET('/api/stats/missing-artists/choices')),
  })
}

/** Hide an artist from the list, link them to one of the library's artists, or clear that. */
export function useChooseScrobbled() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['ScrobbledChoiceIn']) => unwrap(api.PUT('/api/stats/missing-artists/choices', { body })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['listens', 'stats', 'missing-artists'] })
      // (A link moves listens: the counts and the stats follow.)
      qc.invalidateQueries({ queryKey: ['listens', 'stats'] })
    },
  })
}
