import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** What this server does with metadata it looks up or is given by paired servers
 * (Settings → Metadata, admins). */

const key = ['metadata'] as const

export type Metadata = Schemas['MetadataOut']
export type MetadataServer = Schemas['MetadataServerOut']
export type MetadataSuggestion = Schemas['MetadataSuggestionOut']
export type Rule = Metadata['own'][string]
export type Start = NonNullable<Schemas['MetadataRulesIn']['start']>

/** (Looked at again every few seconds while a server's answers are being checked.) */
export function useMetadata() {
  return useQuery({
    queryKey: key,
    queryFn: () => unwrap(api.GET('/api/metadata')),
    refetchInterval: (query) =>
      query.state.data?.servers.some((s) => Object.values(s.answers).some((kind) => (kind.due ?? 0) > 0)) ? 5000 : false,
  })
}

function useChange<A, R>(run: (arg: A) => Promise<R>) {
  const qc = useQueryClient()
  return useMutation({ mutationFn: run, onSettled: () => qc.invalidateQueries({ queryKey: key }) })
}

/** Choose a starting point, or single fields' rules (the rest stay as they are). */
export const useSetMetadataRules = () =>
  useChange((body: { start?: Start; own?: Record<string, Rule>; friends?: Record<string, Rule> }) =>
    unwrap(api.PUT('/api/metadata/rules', { body })),
  )

/** Take a paired server's metadata, or stop (what it gave is taken out). */
export const useTakeMetadataFrom = () =>
  useChange(({ peerId, take }: { peerId: number; take: boolean }) =>
    unwrap(api.PUT('/api/metadata/servers/{peer_id}', { params: { path: { peer_id: peerId } }, body: { take } })),
  )

export const SUGGESTIONS_PAGE = 50

/** The suggestions waiting (of one field, or all), a page at a time. */
export function useMetadataSuggestions(field: string | null, page: number, enabled = true) {
  return useQuery({
    queryKey: [...key, 'suggestions', field, page],
    queryFn: () =>
      unwrap(
        api.GET('/api/metadata/suggestions', {
          params: { query: { field: field ?? undefined, offset: page * SUGGESTIONS_PAGE, limit: SUGGESTIONS_PAGE } },
        }),
      ),
    enabled,
    placeholderData: keepPreviousData,
  })
}

/** Accept or refuse suggestions: the ones named, or every one waiting of a field. */
export const useDecideSuggestions = () =>
  useChange((body: { accept: boolean; ids?: number[]; field?: string }) => unwrap(api.POST('/api/metadata/suggestions/decide', { body })))

export type MetadataMismatch = Schemas['MetadataMismatchOut']

/** Have everything a paired server gave checked against MusicBrainz, in the background. */
export const useCheckMetadataFrom = () =>
  useChange((peerId: number) => unwrap(api.POST('/api/metadata/servers/{peer_id}/check', { params: { path: { peer_id: peerId } } })))

/** What becomes of what a stopped server gave: it stays, or it's all taken out. */
export const useDecideMetadataFrom = () =>
  useChange(({ peerId, keep }: { peerId: number; keep: boolean }) =>
    unwrap(api.POST('/api/metadata/servers/{peer_id}/decide', { params: { path: { peer_id: peerId } }, body: { keep } })),
  )

/** A paired server's answers that weren't what MusicBrainz says: the first `shown` of them. */
export function useMetadataMismatches(peerId: number, shown: number, enabled: boolean) {
  return useQuery({
    queryKey: [...key, 'mismatches', peerId, shown],
    queryFn: () =>
      unwrap(api.GET('/api/metadata/servers/{peer_id}/mismatches', { params: { path: { peer_id: peerId }, query: { limit: shown } } })),
    enabled,
    placeholderData: keepPreviousData,
  })
}
