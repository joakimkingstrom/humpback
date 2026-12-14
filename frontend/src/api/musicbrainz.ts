import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from './client'

const KEY = ['admin', 'musicbrainz'] as const

/** The contact sent to MusicBrainz, and where it's set (none: MusicBrainz isn't asked). */
export function useMusicBrainzContact() {
  return useQuery({ queryKey: KEY, queryFn: () => unwrap(api.GET('/api/admin/musicbrainz')) })
}

/** Set the contact (null: back to the environment's, or none). */
export function useSetMusicBrainzContact() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (contact: string | null) => unwrap(api.PUT('/api/admin/musicbrainz', { body: { contact } })),
    onSuccess: (data) => qc.setQueryData(KEY, data),
  })
}
