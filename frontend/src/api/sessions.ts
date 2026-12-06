import { useQuery } from '@tanstack/react-query'
import { api, ApiError, unwrap, type Schemas } from './client'

export type SavedSession = Schemas['SavedSessionOut']
export type SavedSessionIn = Schemas['SavedSessionIn']

export const sessionKeys = { all: (serverId: number) => ['servers', serverId, 'player', 'sessions'] as const }

/** The sessions saved for later (newest first; a week old, they're gone). */
export function useSavedSessions(serverId: number | null) {
  return useQuery({
    queryKey: sessionKeys.all(serverId ?? 0),
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/player/sessions', { params: { path: { server_id: serverId! } } })),
    enabled: serverId !== null && serverId > 0,
    staleTime: 60_000,
  })
}

export function postSession(serverId: number, body: SavedSessionIn): Promise<SavedSession> {
  return unwrap(api.POST('/api/servers/{server_id}/player/sessions', { params: { path: { server_id: serverId } }, body }))
}

export async function deleteSession(serverId: number, id: number): Promise<void> {
  try {
    await unwrap(
      api.DELETE('/api/servers/{server_id}/player/sessions/{session_id}', { params: { path: { server_id: serverId, session_id: id } } }),
    )
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) throw error // (gone already)
  }
}
