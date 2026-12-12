import { useQuery } from '@tanstack/react-query'
import { api, ApiError, unwrap, type Schemas } from './client'

export type SavedSession = Schemas['SavedSessionOut']
export type SavedSessionIn = Schemas['SavedSessionIn']

export const sessionKeys = { all: (libraryId: number) => ['servers', libraryId, 'player', 'sessions'] as const }

/** The sessions saved for later (newest first; a week old, they're gone). */
export function useSavedSessions(libraryId: number | null) {
  return useQuery({
    queryKey: sessionKeys.all(libraryId ?? 0),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/player/sessions', { params: { path: { library_id: libraryId! } } })),
    enabled: libraryId !== null && libraryId > 0,
    staleTime: 60_000,
  })
}

export function postSession(libraryId: number, body: SavedSessionIn): Promise<SavedSession> {
  return unwrap(api.POST('/api/libraries/{library_id}/player/sessions', { params: { path: { library_id: libraryId } }, body }))
}

export async function deleteSession(libraryId: number, id: number): Promise<void> {
  try {
    await unwrap(
      api.DELETE('/api/libraries/{library_id}/player/sessions/{session_id}', {
        params: { path: { library_id: libraryId, session_id: id } },
      }),
    )
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) throw error // (gone already)
  }
}
