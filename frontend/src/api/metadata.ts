import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** What this server does with metadata it looks up or is given by paired servers
 * (Settings → humpback.network → Metadata, admins). */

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
  useChange((body: { start?: Start; own?: Record<string, Rule>; friends?: Record<string, Rule>; network?: Record<string, Rule> }) =>
    unwrap(api.PUT('/api/metadata/rules', { body })),
  )

/** How many days a paired server must have had what it passes on from other servers before
 * it's taken here (0: never). */
export const useSetMetadataPassed = () => useChange((days: number) => unwrap(api.PUT('/api/metadata/passed', { body: { days } })))

/** Take a paired server's metadata, or stop (what it gave is taken out). */
export const useTakeMetadataFrom = () =>
  useChange(({ peerId, take }: { peerId: number; take: boolean }) =>
    unwrap(api.PUT('/api/metadata/servers/{peer_id}', { params: { path: { peer_id: peerId } }, body: { take } })),
  )

export type SuggestionGroup = Schemas['MetadataSuggestionGroupOut']

/** The suggestions waiting, in groups that can be decided as one: a field, a kind of change
 * (adds, more, changes) and a source, with how many and a few of them. */
export function useSuggestionGroups() {
  return useQuery({ queryKey: [...key, 'groups'], queryFn: () => unwrap(api.GET('/api/metadata/suggestions/groups')) })
}

/** A group's suggestions: the first `shown` of them. */
export function useMetadataSuggestions(group: { field: string; change: SuggestionGroup['change']; peer: number }, shown: number) {
  return useQuery({
    queryKey: [...key, 'suggestions', group.field, group.change, group.peer, shown],
    queryFn: () => unwrap(api.GET('/api/metadata/suggestions', { params: { query: { ...group, limit: shown } } })),
    placeholderData: keepPreviousData,
  })
}

/** Accept or refuse suggestions: the ones named, or a whole group (a field, a kind of change,
 * a source, or any of them together). */
export const useDecideSuggestions = () =>
  useChange((body: { accept: boolean; ids?: number[]; field?: string; change?: SuggestionGroup['change']; peer?: number }) =>
    unwrap(api.POST('/api/metadata/suggestions/decide', { body })),
  )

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
