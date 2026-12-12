import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type LiveSettings = Schemas['LiveSettingsOut']
export type LiveSettingsIn = Schemas['LiveSettingsIn']
export type LiveShow = Schemas['LiveShowOut']
export type Place = Schemas['PlaceOut']
export type ShowFilters = {
  artist?: string
  venue?: string
  from?: string
  to?: string
  starred?: boolean
  tickets?: boolean
  new?: boolean
}

export const liveKeys = {
  all: ['live'] as const,
  settings: () => [...liveKeys.all, 'settings'] as const,
  shows: (filters: ShowFilters) => [...liveKeys.all, 'shows', filters] as const,
}

const busy = (s: LiveSettings | undefined) => s?.refresh_status === 'queued' || s?.refresh_status === 'running'

export function useLiveSettings() {
  return useQuery({
    queryKey: liveKeys.settings(),
    queryFn: () => unwrap(api.GET('/api/live/settings')),
    // Watch a refresh until the worker has finished it.
    refetchInterval: (query) => (busy(query.state.data) ? 3000 : false),
  })
}

export function useLiveShows(filters: ShowFilters, refreshing: boolean) {
  return useQuery({
    queryKey: liveKeys.shows(filters),
    queryFn: () =>
      unwrap(
        api.GET('/api/live/shows', {
          params: {
            query: {
              artist: filters.artist || undefined,
              venue: filters.venue || undefined,
              from: filters.from,
              to: filters.to,
              starred: filters.starred || undefined,
              tickets: filters.tickets || undefined,
              new: filters.new || undefined,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
    refetchInterval: refreshing ? 3000 : false,
  })
}

export function useSaveLiveSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: LiveSettingsIn) => unwrap(api.PUT('/api/live/settings', { body })),
    onSuccess: (data) => {
      qc.setQueryData(liveKeys.settings(), data)
      qc.invalidateQueries({ queryKey: [...liveKeys.all, 'shows'] })
    },
  })
}

export function useForgetLiveSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.DELETE('/api/live/settings')),
    onSuccess: () => qc.invalidateQueries({ queryKey: liveKeys.all }),
  })
}

export function useRefreshLive() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/live/refresh')),
    onSuccess: (data) => qc.setQueryData(liveKeys.settings(), data),
  })
}

export function usePlaces(q: string) {
  return useQuery({
    queryKey: [...liveKeys.all, 'places', q],
    queryFn: () => unwrap(api.GET('/api/live/places', { params: { query: { q } } })),
    enabled: q.length >= 2,
    staleTime: 10 * 60_000,
  })
}

export function useJamBaseKey(enabled: boolean, check = false) {
  return useQuery({
    queryKey: ['admin', 'jambase', check],
    enabled,
    queryFn: () => unwrap(api.GET('/api/admin/jambase', { params: { query: { check } } })),
  })
}

export function useSetJamBaseKey() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (apiKey: string | null) => unwrap(api.PUT('/api/admin/jambase', { body: { api_key: apiKey } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin', 'jambase'] })
      qc.invalidateQueries({ queryKey: liveKeys.settings() })
    },
  })
}

export function useStarShow() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ ids, starred }: { ids: number[]; starred: boolean }) => unwrap(api.PUT('/api/live/stars', { body: { ids, starred } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [...liveKeys.all, 'shows'] })
      qc.invalidateQueries({ queryKey: ['notifications'] }) // unstarred: no "Did you go?"
    },
  })
}

/** Hide a gig (or show it again): it leaves every list, and is unstarred. */
export function useHideShow() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ ids, hidden }: { ids: number[]; hidden: boolean }) => unwrap(api.PUT('/api/live/hidden', { body: { ids, hidden } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [...liveKeys.all, 'shows'] })
      qc.invalidateQueries({ queryKey: ['notifications'] }) // no longer among the new gigs
    },
  })
}

/** Whether the user has a calendar address, and since when (not the address itself). */
export function useCalendarAddress() {
  return useQuery({
    queryKey: [...liveKeys.all, 'calendar'],
    queryFn: () => unwrap(api.GET('/api/live/calendar')),
  })
}

/** A new calendar address: the answer is the only time it's shown. */
export function useNewCalendarAddress() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/live/calendar')),
    onSuccess: ({ exists, created_at }) => qc.setQueryData([...liveKeys.all, 'calendar'], { exists, created_at, url: null }),
  })
}

export function useTicketmasterKey(enabled: boolean) {
  return useQuery({
    queryKey: ['admin', 'ticketmaster'],
    enabled,
    queryFn: () => unwrap(api.GET('/api/admin/ticketmaster')),
  })
}

export function useSetTicketmasterKey() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (apiKey: string | null) => unwrap(api.PUT('/api/admin/ticketmaster', { body: { api_key: apiKey } })),
    onSuccess: (data) => {
      qc.setQueryData(['admin', 'ticketmaster'], data)
      qc.invalidateQueries({ queryKey: liveKeys.settings() })
    },
  })
}

/** How many artists were played in a period (null: all time), for the settings preview. */
export function useListenedCount(periodMonths: number | null) {
  return useQuery({
    queryKey: [...liveKeys.all, 'listened', periodMonths],
    queryFn: () => unwrap(api.GET('/api/live/listened', { params: { query: { period_months: periodMonths ?? undefined } } })),
    placeholderData: keepPreviousData,
  })
}

export function useGotTicket() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ ids, gotTicket }: { ids: number[]; gotTicket: boolean }) =>
      unwrap(api.PUT('/api/live/tickets', { body: { ids, got_ticket: gotTicket } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: [...liveKeys.all, 'shows'] }),
  })
}

/** Make (or rebuild) a gig's before-the-gig playlist now, even one deleted before. */
export function useMakeGigPlaylist() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (showId: number) => unwrap(api.POST('/api/live/shows/{show_id}/playlist', { params: { path: { show_id: showId } } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [...liveKeys.all, 'shows'] })
      void qc.invalidateQueries({ queryKey: ['gigs'] })
    },
  })
}

export function useLiveFeeds() {
  return useQuery({
    queryKey: [...liveKeys.all, 'feeds'],
    queryFn: () => unwrap(api.GET('/api/live/feeds')),
  })
}

export function useAddLiveFeed() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (url: string) => unwrap(api.POST('/api/live/feeds', { body: { url } })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [...liveKeys.all, 'feeds'] })
      qc.invalidateQueries({ queryKey: liveKeys.settings() })
    },
  })
}

export function useRemoveLiveFeed() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/live/feeds/{feed_id}', { params: { path: { feed_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: liveKeys.all }),
  })
}

export function useDataThistle(enabled: boolean) {
  return useQuery({
    queryKey: ['admin', 'datathistle'],
    enabled,
    queryFn: () => unwrap(api.GET('/api/admin/datathistle')),
  })
}

export function useSetDataThistle() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (tokens: { access_token: string; refresh_token: string } | null) =>
      tokens ? unwrap(api.PUT('/api/admin/datathistle', { body: tokens })) : unwrap(api.DELETE('/api/admin/datathistle')),
    onSuccess: (data) => {
      qc.setQueryData(['admin', 'datathistle'], data)
      qc.invalidateQueries({ queryKey: liveKeys.settings() })
    },
  })
}

/** A library artist's upcoming gigs (their page). */
export function useArtistGigs(libraryId: number, ratingKey: number) {
  return useQuery({
    queryKey: [...liveKeys.all, 'shows', 'artist', libraryId, ratingKey],
    queryFn: () =>
      unwrap(
        api.GET('/api/live/artists/{library_id}/{rating_key}/gigs', {
          params: { path: { library_id: libraryId, rating_key: ratingKey } },
        }),
      ),
  })
}

/** The library artists with an upcoming gig (to mark their pictures). */
export function useArtistsWithGigs(libraryId: number | null) {
  return useQuery({
    queryKey: [...liveKeys.all, 'shows', 'artists', libraryId],
    enabled: libraryId != null,
    queryFn: () => unwrap(api.GET('/api/live/artists/{library_id}', { params: { path: { library_id: libraryId! } } })),
    select: (keys) => new Set(keys),
    staleTime: 5 * 60_000,
  })
}

export type OwnGigIn = Schemas['OwnGigIn']
export type GigSharing = Schemas['GigSharingOut']

const sharingKey = [...liveKeys.all, 'sharing'] as const

function useGigChange<A, R>(run: (arg: A) => Promise<R>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: [...liveKeys.all, 'shows'] })
      qc.invalidateQueries({ queryKey: sharingKey })
    },
  })
}

/** Add a gig yourself. */
export const useAddGig = () => useGigChange((gig: OwnGigIn) => unwrap(api.POST('/api/live/shows', { body: gig })))

/** Change a gig you added yourself. */
export const useChangeGig = () =>
  useGigChange(({ id, gig }: { id: number; gig: OwnGigIn }) =>
    unwrap(api.PUT('/api/live/shows/{show_id}', { params: { path: { show_id: id } }, body: gig })),
  )

export const useRemoveGig = () =>
  useGigChange((id: number) => unwrap(api.DELETE('/api/live/shows/{show_id}', { params: { path: { show_id: id } } })))

/** Share one gig with other servers, don't, or (null) let it go by the choice for its source. */
export const useShareGig = () =>
  useGigChange(({ ids, shared }: { ids: number[]; shared: boolean | null }) =>
    unwrap(api.PUT('/api/live/shared', { body: { ids, shared } })),
  )

/** What you share of your gigs with other servers, source by source. */
export function useGigSharing() {
  return useQuery({ queryKey: sharingKey, queryFn: () => unwrap(api.GET('/api/live/sharing')) })
}

export const useSetGigSharing = () =>
  useGigChange((body: { sources: string[]; from_network: boolean }) => unwrap(api.PUT('/api/live/sharing', { body })))
