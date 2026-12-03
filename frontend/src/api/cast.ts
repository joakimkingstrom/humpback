import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Casting: whose Chromecast receiver (plekstender.com's, the admin's own, or Google's), and
 * where this app's own receiver is (to register it). */

export type CastSettings = Schemas['CastOut']

export const castKeys = { settings: ['cast'] as const }

export function useCastSettings(enabled = true) {
  return useQuery({ queryKey: castKeys.settings, queryFn: () => unwrap(api.GET('/api/cast')), staleTime: 10 * 60_000, enabled })
}

export type Receiver = CastSettings['receiver']

export function saveCastSettings(receiver: Receiver, appId: string | null): Promise<CastSettings> {
  return unwrap(api.PUT('/api/admin/cast', { body: { receiver, app_id: appId } }))
}
