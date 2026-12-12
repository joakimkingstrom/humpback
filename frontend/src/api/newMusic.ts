import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type NewMusic = Schemas['NewMusicOut']
export type NewMusicChoice = Schemas['NewMusicIn']

const key = (libraryId: number) => ['servers', libraryId, 'new-music'] as const

/** What's done for new artists and albums on a server (its owner's choices). */
export function useNewMusic(libraryId: number) {
  return useQuery({
    queryKey: key(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/new-music', { params: { path: { library_id: libraryId } } })),
  })
}

export function useSetNewMusic(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: NewMusicChoice) =>
      unwrap(api.PUT('/api/libraries/{library_id}/new-music', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: (data) => qc.setQueryData(key(libraryId), data),
  })
}
