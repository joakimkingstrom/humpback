import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Casting: the admin's Cast app (Plekstender's own receiver), and where its receiver is. */

export type CastSettings = Schemas['CastOut']

export const castKeys = { settings: ['cast'] as const }

export function useCastSettings(enabled = true) {
  return useQuery({ queryKey: castKeys.settings, queryFn: () => unwrap(api.GET('/api/cast')), staleTime: 10 * 60_000, enabled })
}

export function saveCastSettings(appId: string | null): Promise<CastSettings> {
  return unwrap(api.PUT('/api/admin/cast', { body: { app_id: appId } }))
}
