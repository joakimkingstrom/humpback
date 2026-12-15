import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, postRaw, unwrap, type Schemas } from './client'

export type Playlist = Schemas['PlaylistOut']
export type PlaylistDetail = Schemas['PlaylistDetail']
export type Definition = Schemas['Definition']
export type OtherPlaylist = Schemas['OtherPlaylistOut']
export type SeedArtist = Schemas['SeedArtist']
export type SeedTrack = Schemas['SeedTrack']
export type PlaylistIn = Schemas['PlaylistIn']
export type Schedule = NonNullable<PlaylistIn['schedule']>

export const playlistKeys = {
  all: (libraryId: number) => ['servers', libraryId, 'playlists'] as const,
  one: (libraryId: number, id: number) => ['servers', libraryId, 'playlists', id] as const,
  other: (libraryId: number) => ['servers', libraryId, 'other-playlists'] as const,
  search: (libraryId: number, q: string) => ['servers', libraryId, 'playlist-search', q] as const,
  folders: (libraryId: number) => ['servers', libraryId, 'music-folders'] as const,
  suggestions: (libraryId: number, artists: number[], tracks: number[]) =>
    ['servers', libraryId, 'playlist-suggestions', { artists, tracks }] as const,
  preview: (libraryId: number, definition: Definition | null) => ['servers', libraryId, 'playlist-preview', definition] as const,
}

const building = (p: Playlist) => p.status === 'queued' || p.status === 'running'

export function usePlaylists(libraryId: number) {
  return useQuery({
    queryKey: playlistKeys.all(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/playlists', { params: { path: { library_id: libraryId } } })),
    // Watch builds finish.
    refetchInterval: (query) => (query.state.data?.some(building) ? 2000 : false),
  })
}

/** Your playlists that Humpback doesn't build (made by hand, brought over, or imported). */
export function useOtherPlaylists(libraryId: number) {
  return useQuery({
    queryKey: playlistKeys.other(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/playlists/other', { params: { path: { library_id: libraryId } } })),
    staleTime: 5 * 60_000,
  })
}

/** Make an ordinary playlist one Humpback builds (the same playlist, to edit here). */
export function useAdoptPlaylist(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (key: number) =>
      unwrap(api.POST('/api/libraries/{library_id}/playlists/other/{key}/adopt', { params: { path: { library_id: libraryId, key } } })),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: playlistKeys.all(libraryId) })
      void qc.invalidateQueries({ queryKey: playlistKeys.other(libraryId) })
    },
  })
}

export function usePlaylist(libraryId: number, id: number | null) {
  return useQuery({
    queryKey: playlistKeys.one(libraryId, id ?? 0),
    enabled: id !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/playlists/{playlist_id}', {
          params: { path: { library_id: libraryId, playlist_id: id! } },
        }),
      ),
  })
}

/** A playlist's songs as last built (asked again after each build). */
export function usePlaylistSongs(libraryId: number, id: number, builtAt: string | null | undefined) {
  return useQuery({
    queryKey: [...playlistKeys.one(libraryId, id), 'songs', builtAt ?? null] as const,
    // (The last ones stay while it's asked again, so a track moved doesn't blink.)
    placeholderData: (last) => last,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/playlists/{playlist_id}/songs', {
          params: { path: { library_id: libraryId, playlist_id: id } },
        }),
      ),
  })
}

export function usePlaylistSearch(libraryId: number, q: string) {
  return useQuery({
    queryKey: playlistKeys.search(libraryId, q),
    enabled: q.length >= 2,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/playlists/search', {
          params: { path: { library_id: libraryId }, query: { q } },
        }),
      ),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
}

/** The library's music folders, to leave one out of a playlist or a station. */
export function useMusicFolders(libraryId: number) {
  return useQuery({
    queryKey: playlistKeys.folders(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/playlists/folders', { params: { path: { library_id: libraryId } } })),
    staleTime: 5 * 60_000,
  })
}

/** Whether the library has more than one music folder (so one can be left out). */
export function useHasFolders(libraryId: number) {
  return (useMusicFolders(libraryId).data?.length ?? 0) > 1
}

export async function fetchTagArtists(libraryId: number, tagId: number) {
  return unwrap(
    api.GET('/api/libraries/{library_id}/playlists/tag-artists', {
      params: { path: { library_id: libraryId }, query: { tag_id: tagId } },
    }),
  )
}

export function useSuggestions(libraryId: number, artists: number[], tracks: number[]) {
  return useQuery({
    queryKey: playlistKeys.suggestions(libraryId, artists, tracks),
    enabled: artists.length + tracks.length > 0,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/playlists/suggestions', {
          params: { path: { library_id: libraryId }, query: { artists, tracks } },
        }),
      ),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  })
}

export function usePreview(libraryId: number, definition: Definition | null) {
  return useQuery({
    queryKey: playlistKeys.preview(libraryId, definition),
    enabled: definition !== null,
    queryFn: () =>
      unwrap(
        api.POST('/api/libraries/{library_id}/playlists/preview', {
          params: { path: { library_id: libraryId } },
          body: definition!,
        }),
      ),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  })
}

export function useSavePlaylist(libraryId: number, id: number | null) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: PlaylistIn) =>
      id === null
        ? unwrap(api.POST('/api/libraries/{library_id}/playlists', { params: { path: { library_id: libraryId } }, body }))
        : unwrap(
            api.PUT('/api/libraries/{library_id}/playlists/{playlist_id}', {
              params: { path: { library_id: libraryId, playlist_id: id } },
              body,
            }),
          ),
    onSuccess: () => qc.invalidateQueries({ queryKey: playlistKeys.all(libraryId) }),
  })
}

/** The tracks of a playlist made by hand, in their new order (one moved or taken out). */
export function useSetPlaylistTracks(libraryId: number, id: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (itemKeys: number[]) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/playlists/{playlist_id}/songs', {
          params: { path: { library_id: libraryId, playlist_id: id } },
          body: { item_keys: itemKeys },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: playlistKeys.all(libraryId) }),
  })
}

export function useRebuildPlaylist(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/playlists/{playlist_id}/build', {
          params: { path: { library_id: libraryId, playlist_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: playlistKeys.all(libraryId) }),
  })
}

export function useDeletePlaylist(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, builtToo }: { id: number; builtToo: boolean }) =>
      unwrap(
        api.DELETE('/api/libraries/{library_id}/playlists/{playlist_id}', {
          params: { path: { library_id: libraryId, playlist_id: id }, query: { built_too: builtToo } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: playlistKeys.all(libraryId) }),
  })
}

export type PlaylistImportPreview = Schemas['PlaylistImportPreviewOut']

/** Read a playlist file (CSV, M3U, JSPF) and match its songs to this server's library. */
export function usePreviewPlaylistImport(libraryId: number) {
  return useMutation({
    mutationFn: (file: File) =>
      postRaw<PlaylistImportPreview>(
        `/api/libraries/${libraryId}/playlists/import/preview?filename=${encodeURIComponent(file.name)}`,
        file,
        file.type || 'application/octet-stream',
      ),
  })
}

export function useCreatePlaylistImport(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['PlaylistImportIn']) =>
      unwrap(api.POST('/api/libraries/{library_id}/playlists/import', { params: { path: { library_id: libraryId } }, body })),
    // (It's one of your playlists now: Play lists it.)
    onSuccess: () => void qc.invalidateQueries({ queryKey: playlistKeys.other(libraryId) }),
  })
}

/** Which service a playlist link is from (Spotify unless it's a Tidal one). */
const linkService = (url: string): 'tidal' | 'spotify' => (/(^|[/.])tidal\.com\//i.test(url) ? 'tidal' : 'spotify')

/** Read a public Spotify or Tidal playlist (its link) and match its songs. */
export function usePreviewLinkImport(libraryId: number) {
  return useMutation({
    mutationFn: (url: string) => {
      const params = { path: { library_id: libraryId } }
      return unwrap(
        linkService(url) === 'tidal'
          ? api.POST('/api/libraries/{library_id}/playlists/import/tidal', { params, body: { url } })
          : api.POST('/api/libraries/{library_id}/playlists/import/spotify', { params, body: { url } }),
      )
    },
  })
}

export function useSpotifyApp(enabled: boolean) {
  return useQuery({ queryKey: ['admin', 'spotify'], enabled, queryFn: () => unwrap(api.GET('/api/admin/spotify')) })
}

export function useSetSpotifyApp() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['SpotifyAppIn']) => unwrap(api.PUT('/api/admin/spotify', { body })),
    onSuccess: (data) => qc.setQueryData(['admin', 'spotify'], data),
  })
}

/** Songs onto the end of a playlist (the menu's "Add to a playlist"). */
export function addToPlaylist(libraryId: number, id: number, itemKeys: number[]): Promise<Playlist> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/playlists/{playlist_id}/songs', {
      params: { path: { library_id: libraryId, playlist_id: id } },
      body: { item_keys: itemKeys },
    }),
  )
}

/** A new playlist of just these songs, in this order (the menu's "A new playlist…"). */
export function newPlaylistOf(libraryId: number, name: string, itemKeys: number[]): Promise<Playlist> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/playlists', {
      params: { path: { library_id: libraryId } },
      body: {
        name,
        definition: {
          tracks: itemKeys,
          order: 'listed',
          limit: null,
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
