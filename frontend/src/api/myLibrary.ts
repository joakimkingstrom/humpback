import { keepPreviousData, queryOptions, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import { keys } from './hooks'
import type { Choice, Rule } from '../myLibrary/rule'

/** My library: the part of the server's library a person has made their own. */

export type MyLibrary = Schemas['MyLibraryOut']
export type LibraryArtist = Schemas['MyLibraryArtistOut']
export type Example = Schemas['MyLibraryExampleOut']

const PART = 'my-library'
const myKeys = {
  mine: (libraryId: number) => ['servers', libraryId, PART] as const,
  artists: (libraryId: number) => ['servers', libraryId, PART, 'artists'] as const,
  preview: (libraryId: number, rule: Rule | null) => ['servers', libraryId, PART, 'preview', rule] as const,
}
const path = (libraryId: number) => ({ path: { library_id: libraryId } })

export const myLibrary = (libraryId: number) =>
  queryOptions({
    queryKey: myKeys.mine(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/my-library', { params: path(libraryId) })),
  })

export function useMyLibrary(libraryId: number | null) {
  return useQuery({ enabled: libraryId !== null, ...myLibrary(libraryId ?? 0) })
}

/** Every artist of the server's own, to choose from, the best known first. */
export const artistsToChoose = (libraryId: number) =>
  queryOptions({
    queryKey: myKeys.artists(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/my-library/artists', { params: path(libraryId) })),
    staleTime: 10 * 60_000,
  })

export function useArtistsToChoose(libraryId: number) {
  return useQuery(artistsToChoose(libraryId))
}

/** What a rule comes to, saved or not: where it puts every artist, and what each degree gives.
 * (However far it strays now: the answer has every degree in it, so it isn't asked again.) */
export function useRulePreview(libraryId: number, asked: Rule | null) {
  const rule = asked && { ...asked, degrees: 0 }
  return useQuery({
    queryKey: myKeys.preview(libraryId, rule),
    enabled: rule !== null,
    queryFn: () => unwrap(api.POST('/api/libraries/{library_id}/my-library/preview', { params: path(libraryId), body: rule! })),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    gcTime: 60_000,
  })
}

/** It's another library now: all that's been asked of it is asked again. (`shown` false: only
 * when it's next needed, while someone's still choosing on My library's own page.) */
function another(qc: QueryClient, libraryId: number, mine: MyLibrary, shown = true) {
  qc.setQueryData(myKeys.mine(libraryId), mine)
  void qc.invalidateQueries({
    predicate: (q) => q.queryKey[2] !== PART,
    refetchType: shown ? 'active' : 'none',
  })
  if (!shown) void qc.invalidateQueries({ queryKey: keys.servers, exact: true })
}

/** Make it, or change its rule. One at a time, in order. `shown`: the lists on screen follow
 * at once. */
export function useSaveMyLibrary(libraryId: number, shown = false) {
  const qc = useQueryClient()
  return useMutation({
    scope: { id: `my-library-${libraryId}` },
    mutationFn: (body: Schemas['MyLibraryIn']) =>
      unwrap(api.PUT('/api/libraries/{library_id}/my-library', { params: path(libraryId), body })),
    onSuccess: (mine) => another(qc, libraryId, mine, shown),
  })
}

/** See My library, or this server's. */
export function useShowMyLibrary(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (on: boolean) => unwrap(api.PUT('/api/libraries/{library_id}/my-library/on', { params: path(libraryId), body: { on } })),
    onSuccess: (mine) => another(qc, libraryId, mine),
  })
}

/** Forget it, to start over. */
export function useForgetMyLibrary(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.DELETE('/api/libraries/{library_id}/my-library', { params: path(libraryId) })),
    onSuccess: (mine) => another(qc, libraryId, mine),
  })
}

/** How far outside My library radios and DJs go (null: they keep to it). */
export function useRadioDegrees(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    scope: { id: `my-library-${libraryId}` },
    mutationFn: (radio_degrees: number | null) =>
      unwrap(api.PUT('/api/libraries/{library_id}/my-library/radios', { params: path(libraryId), body: { radio_degrees } })),
    onSuccess: (mine) => qc.setQueryData(myKeys.mine(libraryId), mine),
  })
}

/** Add an artist to My library or leave them out, from anywhere in the app. */
export function useChooseArtist(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    scope: { id: `my-library-${libraryId}` },
    mutationFn: ({ key, choice }: { key: number; choice: Choice }) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/my-library/artists/{item_key}', {
          params: { path: { library_id: libraryId, item_key: key } },
          body: { choice },
        }),
      ),
    onSuccess: (mine) => another(qc, libraryId, mine),
  })
}

/** Tracks to hear what a rule sounds like, none of those in `avoid` while there are others. */
export function fetchExamples(libraryId: number, rule: Rule, avoid: number[], count = 8): Promise<Example[]> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/my-library/examples', {
      params: path(libraryId),
      body: { rule, avoid: avoid.slice(-500), count },
    }),
  )
}
