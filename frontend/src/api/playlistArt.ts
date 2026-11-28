import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, postRaw, unwrap, type Schemas } from './client'

export type ArtStyle = Schemas['ArtStyle']
export type ArtPreset = Schemas['PlaylistArtPresetOut']
export type ArtPreview = Schemas['ArtPreviewOut']

export const artKeys = {
  presets: (serverId: number) => ['servers', serverId, 'playlist-art', 'presets'] as const,
}

/** The server's looks for playlist images. */
export function useArtPresets(serverId: number) {
  return useQuery({
    queryKey: artKeys.presets(serverId),
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/playlist-art/presets', { params: { path: { server_id: serverId } } })),
  })
}

/** The owner: add a preset, change one, delete one, or make one the default (or the gigs' one). */
export function useEditArtPresets(serverId: number) {
  const qc = useQueryClient()
  const refresh = () => qc.invalidateQueries({ queryKey: artKeys.presets(serverId) })
  const path = { server_id: serverId }
  return {
    add: useMutation({
      mutationFn: (body: Schemas['PlaylistArtPresetIn']) =>
        unwrap(api.POST('/api/servers/{server_id}/playlist-art/presets', { params: { path }, body })),
      onSuccess: refresh,
    }),
    save: useMutation({
      mutationFn: ({ id, ...body }: Schemas['PlaylistArtPresetIn'] & { id: number }) =>
        unwrap(api.PUT('/api/servers/{server_id}/playlist-art/presets/{preset_id}', { params: { path: { ...path, preset_id: id } }, body })),
      onSuccess: refresh,
    }),
    remove: useMutation({
      mutationFn: (id: number) =>
        unwrap(api.DELETE('/api/servers/{server_id}/playlist-art/presets/{preset_id}', { params: { path: { ...path, preset_id: id } } })),
      onSuccess: refresh,
    }),
    role: useMutation({
      mutationFn: ({ id, role }: { id: number; role: 'default' | 'gigs' }) =>
        unwrap(
          api.PUT('/api/servers/{server_id}/playlist-art/presets/{preset_id}/role', {
            params: { path: { ...path, preset_id: id } },
            body: { role },
          }),
        ),
      onSuccess: (data) => qc.setQueryData(artKeys.presets(serverId), data),
    }),
  }
}

/** An image drawn by the server for a style and a name (kept while the next one loads). */
export function useArtPreview(serverId: number, body: Schemas['ArtPreviewIn'] | null) {
  return useQuery({
    queryKey: [...artKeys.presets(serverId).slice(0, 3), 'preview', body] as const,
    queryFn: () =>
      unwrap(api.POST('/api/servers/{server_id}/playlist-art/preview', { params: { path: { server_id: serverId } }, body: body! })),
    enabled: body !== null,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  })
}

export type PlaylistArt = Schemas['PlaylistArt']

/** An artist's photos on fanart.tv, to choose one (none without a key or a photo). */
export function useArtistPhotos(serverId: number, artistKey: number | null) {
  return useQuery({
    queryKey: ['servers', serverId, 'playlist-art', 'artist-photos', artistKey] as const,
    queryFn: () =>
      unwrap(
        api.GET('/api/servers/{server_id}/playlist-art/artist-photos', {
          params: { path: { server_id: serverId }, query: { artist_key: artistKey! } },
        }),
      ),
    enabled: artistKey !== null,
    staleTime: 10 * 60_000,
  })
}

/** Upload an image for a playlist: its id, to use as the playlist's image. */
export function useUploadPlaylistImage(serverId: number) {
  return useMutation({
    mutationFn: (file: File) =>
      postRaw<Schemas['ArtUploadOut']>(`/api/servers/${serverId}/playlist-art/uploads`, file, 'application/octet-stream'),
  })
}
