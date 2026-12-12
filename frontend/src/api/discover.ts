import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type ArtistSuggestion = Schemas['ArtistSuggestionOut']

const keys = {
  all: (libraryId: number) => ['servers', libraryId, 'library', 'discover'] as const,
}

/** Artists to add: not in the library, similar to the most library artists. */
export function useArtistSuggestions(libraryId: number, hidden: boolean, limit: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), hidden, limit],
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/discover', {
          params: { path: { library_id: libraryId }, query: { hidden, limit } },
        }),
      ),
  })
}

/** Hide an artist from the suggestions, or bring one back. */
export function useHideSuggestion(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ artist, hide }: { artist: ArtistSuggestion; hide: boolean }) =>
      hide
        ? unwrap(
            api.POST('/api/libraries/{library_id}/library/discover/hidden', {
              params: { path: { library_id: libraryId } },
              body: { key: artist.key, name: artist.name },
            }),
          )
        : unwrap(
            api.DELETE('/api/libraries/{library_id}/library/discover/hidden/{key}', {
              params: { path: { library_id: libraryId, key: artist.key } },
            }),
          ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all(libraryId) }),
  })
}
