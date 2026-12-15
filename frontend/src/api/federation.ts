import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Other Humpback servers this one is paired with (Settings → humpback.network, admins). */

const key = ['federation'] as const

export type Peer = Schemas['PeerOut']

export function useFederation() {
  return useQuery({ queryKey: key, queryFn: () => unwrap(api.GET('/api/federation')) })
}

function useChange<A, R>(run: (arg: A) => Promise<R>) {
  const qc = useQueryClient()
  return useMutation({ mutationFn: run, onSettled: () => qc.invalidateQueries({ queryKey: key }) })
}

export const useRenameServer = () => useChange((name: string) => unwrap(api.PUT('/api/federation/name', { body: { name } })))

/** A link for another server to pair with this one: it's in the answer, and nowhere after. */
export const useMakePeerInvite = () =>
  useChange((note: string) => unwrap(api.POST('/api/federation/invites', { body: { note: note || null } })))

export const useRemovePeerInvite = () =>
  useChange((id: number) => unwrap(api.DELETE('/api/federation/invites/{invite_id}', { params: { path: { invite_id: id } } })))

/** Pair with the server a link came from. */
export const usePairWith = () => useChange((link: string) => unwrap(api.POST('/api/federation/pairings', { body: { link } })))

export const useEndPairing = () =>
  useChange((id: number) => unwrap(api.DELETE('/api/federation/pairings/{peer_id}', { params: { path: { peer_id: id } } })))

/** A pairing's limits: requests an hour, and megabytes of music a day for each of its people. */
export const useLimitPairing = () =>
  useChange(({ id, perHour, mbPerDay, showsPeople }: { id: number; perHour?: number; mbPerDay?: number; showsPeople?: boolean }) =>
    unwrap(
      api.PATCH('/api/federation/pairings/{peer_id}', {
        params: { path: { peer_id: id } },
        body: { requests_per_hour: perHour ?? null, stream_mb_per_day: mbPerDay ?? null, shows_people: showsPeople ?? null },
      }),
    ),
  )

/** The names a paired server's people sign in with there, when it shows them to this one
 * (`listed` false: they're typed instead). */
export function usePeerPeople(peerId: number) {
  return useQuery({
    queryKey: ['federation', 'people', peerId],
    queryFn: () => unwrap(api.GET('/api/federation/pairings/{peer_id}/people', { params: { path: { peer_id: peerId } } })),
    staleTime: 60_000,
  })
}

/** Take every kind from a paired server or none, and give it every kind or none, at once. */
export const useSetAllExchanges = () =>
  useChange(({ id, take, give }: { id: number; take?: boolean; give?: boolean }) =>
    unwrap(
      api.PUT('/api/federation/pairings/{peer_id}/exchange', {
        params: { path: { peer_id: id } },
        body: { take: take ?? null, give: give ?? null },
      }),
    ),
  )

/** What a paired server and this one give each other besides their libraries (the sound analysis;
 * similar artists, styles, moods and popularity): take it from that server or not (what it gave
 * is taken out), give it or not. */
export const useSetExchange = () =>
  useChange(({ id, kind, take, give }: { id: number; kind: Schemas['PeerExchangeOut']['kind']; take?: boolean; give?: boolean }) =>
    unwrap(
      api.PUT('/api/federation/pairings/{peer_id}/exchange/{kind}', {
        params: { path: { peer_id: id, kind } },
        body: { take: take ?? null, give: give ?? null },
      }),
    ),
  )

// --- sharing this server's library with people at a paired server ---

export type SharedWith = Schemas['PeerGrantOut']

const sharedKey = (peerId: number) => ['federation', 'shared-with', peerId] as const

/** Which of a paired server's people this server's library is shared with, and what each has used. */
export function useSharedWith(peerId: number) {
  return useQuery({
    queryKey: sharedKey(peerId),
    queryFn: () => unwrap(api.GET('/api/federation/pairings/{peer_id}/grants', { params: { path: { peer_id: peerId } } })),
  })
}

/** Everyone at every paired server the library is shared with, with their server's name
 * (Users & access). */
export function useEveryoneSharedWith() {
  return useQuery({ queryKey: ['federation', 'shared-with-all'], queryFn: () => unwrap(api.GET('/api/federation/grants')) })
}

/** Share the library with one of that server's people, by their name there. */
export const useShareWith = () =>
  useChange(({ id, person }: { id: number; person: string }) =>
    unwrap(api.POST('/api/federation/pairings/{peer_id}/grants', { params: { path: { peer_id: id } }, body: { person } })),
  )

export const useStopSharing = () =>
  useChange(({ id, grant }: { id: number; grant: number }) =>
    unwrap(api.DELETE('/api/federation/pairings/{peer_id}/grants/{grant_id}', { params: { path: { peer_id: id, grant_id: grant } } })),
  )

// --- libraries paired servers share with the person signed in ---

export type SharedLibrary = Schemas['SharedLibraryOut']

const mineKey = ['shared-libraries'] as const

export function useSharedLibraries() {
  return useQuery({ queryKey: mineKey, queryFn: () => unwrap(api.GET('/api/shared-libraries')) })
}

/** After a change to what's shared with the person: the list, and the library it's part of. */
function useMine<A>(run: (arg: A) => Promise<Schemas['SharedLibrariesOut']>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (now) => {
      qc.setQueryData(mineKey, now)
      void qc.invalidateQueries({ queryKey: ['servers'] })
      // (An offer taken: its notification goes.)
      void qc.invalidateQueries({ queryKey: ['notifications'] })
    },
  })
}

export const useAcceptShared = () =>
  useMine((id: number) => unwrap(api.POST('/api/shared-libraries/{share_id}/accept', { params: { path: { share_id: id } } })))

export const useLeaveShared = () =>
  useMine((id: number) => unwrap(api.DELETE('/api/shared-libraries/{share_id}', { params: { path: { share_id: id } } })))

/** Ask the paired servers again what they share (they're asked every hour anyway). */
export const useRefreshShared = () => useMine(() => unwrap(api.POST('/api/shared-libraries/refresh')))

/** Ask a paired server whether it still knows this one. */
export const useSayHello = () =>
  useChange((id: number) => unwrap(api.POST('/api/federation/pairings/{peer_id}/hello', { params: { path: { peer_id: id } } })))

/** A new key for this server; the paired servers are told. */
export const useChangeKey = () => useChange(() => unwrap(api.POST('/api/federation/key')))

/** humpback.network: servers finding each other without being paired (off until turned on). */
const openKey = ['federation', 'open'] as const

export function useOpenNetwork() {
  return useQuery({ queryKey: openKey, queryFn: () => unwrap(api.GET('/api/federation/open')) })
}

/** Take part or stop, and how other servers reach this one (a half left out stays). */
export const useSetOpenNetwork = () =>
  useChange((body: { on?: boolean; through_buoy?: boolean }) => unwrap(api.PUT('/api/federation/open', { body })))

const censusKey = ['federation', 'census'] as const

/** The network's figures as this server adds them up (while it takes part). */
export function useCensus(enabled: boolean) {
  return useQuery({ queryKey: censusKey, queryFn: () => unwrap(api.GET('/api/federation/census')), enabled })
}

/** Be counted in the network's figures, or not. */
export const useSetCensus = () => useChange((on: boolean) => unwrap(api.PUT('/api/federation/census', { body: { on } })))

const mapKey = ['federation', 'map'] as const

/** The network's map as this server sees it: the gaps in its library (while it takes part). */
export function useNetworkMap(enabled: boolean) {
  return useQuery({ queryKey: mapKey, queryFn: () => unwrap(api.GET('/api/federation/map')), enabled })
}

/** Give this library's shape to servers it meets, or not. */
export const useSetNetworkMap = () => useChange((on: boolean) => unwrap(api.PUT('/api/federation/map', { body: { on } })))

const analysisKey = ['federation', 'analysis'] as const

/** The sound analysis over humpback.network: the switches, what was taken, what's on offer. */
export function useOpenAnalysis(enabled: boolean) {
  return useQuery({ queryKey: analysisKey, queryFn: () => unwrap(api.GET('/api/federation/analysis')), enabled })
}

/** Give this server's analysis to humpback.network's servers, or take theirs, or not. */
export const useSetOpenAnalysis = () =>
  useChange((body: { give?: boolean; take?: boolean }) => unwrap(api.PUT('/api/federation/analysis', { body })))

const saidKey = ['federation', 'said'] as const

/** Similar artists, styles and moods over humpback.network: the switches and what was filled. */
export function useOpenSaid(enabled: boolean) {
  return useQuery({ queryKey: saidKey, queryFn: () => unwrap(api.GET('/api/federation/said')), enabled })
}

export const useSetOpenSaid = () =>
  useChange((body: { give?: boolean; take?: boolean }) => unwrap(api.PUT('/api/federation/said', { body })))

const textsKey = ['federation', 'texts'] as const

/** What's written about artists and albums over humpback.network: the switches and the counts. */
export function useOpenTexts(enabled: boolean) {
  return useQuery({ queryKey: textsKey, queryFn: () => unwrap(api.GET('/api/federation/texts')), enabled })
}

export const useSetOpenTexts = () =>
  useChange((body: { give?: boolean; take?: boolean }) => unwrap(api.PUT('/api/federation/texts', { body })))

const picturesKey = ['federation', 'pictures'] as const

/** Which of fanart.tv's pictures people chose for artists, over humpback.network: counted for
 * what's popular here, never agreed on. */
export function useOpenPictures(enabled: boolean) {
  return useQuery({ queryKey: picturesKey, queryFn: () => unwrap(api.GET('/api/federation/pictures')), enabled })
}

export const useSetOpenPictures = () =>
  useChange((body: { give?: boolean; take?: boolean }) => unwrap(api.PUT('/api/federation/pictures', { body })))

/** The day's budget for everything this server does with humpback.network: megabytes (given
 * and taken together) and requests (asked and answered together). */
export const useSetOpenBudget = () =>
  useChange((body: { mb_a_day?: number; requests_a_day?: number }) => unwrap(api.PUT('/api/federation/open/budget', { body })))

/** Block a server this one knows of, or unblock it. */
export const useBlockOpenServer = () =>
  useChange(({ keyId, blocked }: { keyId: string; blocked: boolean }) =>
    blocked
      ? unwrap(api.POST('/api/federation/open/servers/{key_id}/block', { params: { path: { key_id: keyId } } }))
      : unwrap(api.DELETE('/api/federation/open/servers/{key_id}/block', { params: { path: { key_id: keyId } } })),
  )

/** Block the server at an address, met or not. */
export const useBlockOpenAddress = () =>
  useChange((address: string) => unwrap(api.POST('/api/federation/open/blocked', { body: { address } })))

/** Forget the servers of humpback.network this one learnt of (only while it's off). */
export const useForgetOpenServers = () => useChange(() => unwrap(api.DELETE('/api/federation/open/servers')))

export const useAddOpenServer = () =>
  useChange((address: string) => unwrap(api.POST('/api/federation/open/servers', { body: { address } })))

const gigsKey = ['federation', 'gigs'] as const

/** Gigs between servers, as the admin sees it (while this server takes part). */
export function useSharedGigs(enabled: boolean) {
  return useQuery({ queryKey: gigsKey, queryFn: () => unwrap(api.GET('/api/federation/gigs')), enabled })
}

/** Give out the gigs people here chose to share, or none. */
export const useSetSharedGigs = () => useChange((on: boolean) => unwrap(api.PUT('/api/federation/gigs', { body: { on } })))
