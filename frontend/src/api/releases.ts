import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type ReleaseKind = Schemas['ReleaseOut']['kind']
export type Release = Schemas['ReleaseOut']
export type NewRelease = Schemas['NewReleaseOut']

const PAGE = 20

const keys = {
  all: (libraryId: number) => ['servers', libraryId, 'releases'] as const,
}

export function useNewReleases(
  libraryId: number,
  kinds: ReleaseKind[],
  includeHidden: boolean,
  /** Whom you follow: a change finds other artists' releases. */
  settings: Required<Schemas['ReleaseSettings']>,
) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'new', kinds, includeHidden, settings.follow_rating, settings.follow_top],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/releases/new', {
          params: { path: { library_id: libraryId }, query: { kind: kinds, include_hidden: includeHidden } },
        }),
      ),
    placeholderData: keepPreviousData,
  })
}

export function useMissingReleases(libraryId: number, kinds: ReleaseKind[], q: string, includeHidden: boolean) {
  return useInfiniteQuery({
    queryKey: [...keys.all(libraryId), 'missing', kinds, q, includeHidden],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/releases/missing', {
          params: {
            path: { library_id: libraryId },
            query: { kind: kinds, include_hidden: includeHidden, offset: pageParam, limit: PAGE, ...(q ? { q } : {}) },
          },
        }),
      ),
    getNextPageParam: (last, pages) => {
      const seen = pages.reduce((n, p) => n + p.artists.length, 0)
      return seen < last.total_artists ? seen : undefined
    },
    placeholderData: keepPreviousData,
  })
}

/** Hide a release from these lists (or show it again). */
export function useHideRelease(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ mbid, hide }: { mbid: string; hide: boolean }) => {
      const params = { path: { library_id: libraryId, mbid } }
      return unwrap(
        hide
          ? api.PUT('/api/libraries/{library_id}/releases/hidden/{mbid}', { params })
          : api.DELETE('/api/libraries/{library_id}/releases/hidden/{mbid}', { params }),
      )
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all(libraryId) }),
  })
}

/** "2019-05-21" → "21 May 2019", "2019-05" → "May 2019", "2019" stays. */
export function formatReleaseDate(value: string | null | undefined): string {
  if (!value) return 'Date unknown'
  const [y, m, d] = value.split('-').map(Number)
  if (!m) return String(y)
  const date = new Date(y, m - 1, d || 1)
  return new Intl.DateTimeFormat(
    undefined,
    d ? { day: 'numeric', month: 'short', year: 'numeric' } : { month: 'long', year: 'numeric' },
  ).format(date)
}
