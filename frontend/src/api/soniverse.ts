import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from './client'
import type { Playlist } from './playlists'

/** The soniverse (Library → Soniverse): the library's artists placed by what they sound like. */

export const soniverseKeys = { map: (libraryId: number, whole = false) => ['servers', libraryId, 'soniverse', { whole }] as const }

/** (whole: all of this server's artists, not only those in My library.) */
export function useSoniverse(libraryId: number, whole = false) {
  return useQuery({
    queryKey: soniverseKeys.map(libraryId, whole),
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/soniverse', {
          params: { path: { library_id: libraryId }, query: { whole: whole || undefined } },
        }),
      ),
    // (Worked out once a day at most.)
    staleTime: 10 * 60_000,
  })
}

/** The chosen artists' tracks, shuffled, for playing them. */
export async function soniverseTracks(libraryId: number, artists: number[]): Promise<number[]> {
  const out = await unwrap(
    api.POST('/api/libraries/{library_id}/soniverse/tracks', {
      params: { path: { library_id: libraryId } },
      body: { artists: artists.slice(0, 500) },
    }),
  )
  return out.item_keys
}

/** A playlist of these artists' tracks (rebuilt by hand, like the builder's). */
export function newArtistsPlaylist(libraryId: number, name: string, artists: number[]): Promise<Playlist> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/playlists', {
      params: { path: { library_id: libraryId } },
      body: {
        name,
        definition: {
          artists: artists.slice(0, 500),
          order: 'random',
          limit: 500,
          forgotten: false,
          long_unheard: false,
          all_covers: false,
          whole_library: false,
        },
        schedule: 'manual',
      },
    }),
  )
}
