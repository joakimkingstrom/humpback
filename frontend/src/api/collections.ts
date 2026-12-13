import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type Collection = Schemas['CollectionOut']
export type CollectionItem = Schemas['CollectionItemOut']
export type CollectionKind = Collection['kind']

export const collectionKeys = {
  all: (libraryId: number) => ['servers', libraryId, 'collections'] as const,
  one: (libraryId: number, id: number) => ['servers', libraryId, 'collections', id] as const,
}

const path = (libraryId: number) => ({ params: { path: { library_id: libraryId } } })
const one = (libraryId: number, id: number) => ({ params: { path: { library_id: libraryId, collection_id: id } } })

/** The library's collections, by name (everyone using it sees them). */
export function useCollections(libraryId: number) {
  return useQuery({
    queryKey: collectionKeys.all(libraryId),
    enabled: libraryId > 0,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/collections', path(libraryId))),
    staleTime: 60_000,
  })
}

/** One collection, and what's in it in its order. */
export function useCollection(libraryId: number, id: number) {
  return useQuery({
    queryKey: collectionKeys.one(libraryId, id),
    enabled: libraryId > 0 && id > 0,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/collections/{collection_id}', one(libraryId, id))),
  })
}

function useRefresh(libraryId: number) {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: collectionKeys.all(libraryId) })
}

export function newCollection(
  libraryId: number,
  body: { title: string; kind: CollectionKind; item_keys?: number[]; summary?: string | null },
) {
  return unwrap(api.POST('/api/libraries/{library_id}/collections', { ...path(libraryId), body: { item_keys: [], ...body } }))
}

export function addToCollection(libraryId: number, id: number, keys: number[]) {
  return unwrap(
    api.POST('/api/libraries/{library_id}/collections/{collection_id}/items', { ...one(libraryId, id), body: { item_keys: keys } }),
  )
}

export function useNewCollection(libraryId: number) {
  const refresh = useRefresh(libraryId)
  return useMutation({
    mutationFn: (body: { title: string; kind: CollectionKind; summary?: string | null }) => newCollection(libraryId, body),
    onSuccess: () => void refresh(),
  })
}

/** Rename it, change its words, or what's in it and in what order (the whole list). */
export function useChangeCollection(libraryId: number, id: number) {
  const refresh = useRefresh(libraryId)
  return useMutation({
    mutationFn: (body: { title?: string; summary?: string; item_keys?: number[] }) =>
      unwrap(api.PATCH('/api/libraries/{library_id}/collections/{collection_id}', { ...one(libraryId, id), body })),
    onSuccess: () => void refresh(),
  })
}

export function useDeleteCollection(libraryId: number) {
  const refresh = useRefresh(libraryId)
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/libraries/{library_id}/collections/{collection_id}', one(libraryId, id))),
    onSuccess: () => void refresh(),
  })
}
