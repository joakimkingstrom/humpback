import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import { usePlayerSettings } from './hooks'

export type SonicKind = 'effnet_track' | 'effnet' | 'clap'
export type SonicTrack = Schemas['SonicRoundTrackOut']
export type FollowRound = Schemas['SonicFollowRoundOut']
export type HeavierRound = Schemas['SonicHeavierRoundOut']
export type HearRound = Schemas['SonicHearRoundOut']

/** How much of the library our own sonic analysis covers. */
export function useSonicStatus(serverId: number | undefined) {
  return useQuery({
    queryKey: ['sonic', serverId, 'status'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic', { params: { path: { server_id: serverId! } } })),
    enabled: serverId !== undefined,
  })
}

/** Of Plex's nearest tracks, how many are ours too (worked out when asked: it takes a moment). */
export function useSonicCompare(serverId: number | undefined, by: SonicKind, enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', serverId, 'compare', by],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic/compare', { params: { path: { server_id: serverId! }, query: { by } } })),
    enabled: enabled && serverId !== undefined,
    staleTime: 10 * 60_000,
  })
}

export function useFollowResults(serverId: number | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', serverId, 'follow'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic/follow', { params: { path: { server_id: serverId! } } })),
    enabled: enabled && serverId !== undefined,
  })
}

/** A new "which sounds more like it?" round (in the code: a follow round) (null: nothing to ask about). */
export function useNextFollow(serverId: number) {
  return useMutation({
    mutationFn: (by: SonicKind) =>
      unwrap(api.POST('/api/servers/{server_id}/sonic/follow/next', { params: { path: { server_id: serverId }, query: { by } } })),
  })
}

/** Answer a round; the answer says which of the two was ours. */
export function useAnswerFollow(serverId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, pick, odd }: { id: number; pick: Schemas['SonicFollowPickIn']['pick']; odd: ('first' | 'second')[] }) =>
      unwrap(
        api.POST('/api/servers/{server_id}/sonic/follow/{round_id}', {
          params: { path: { server_id: serverId, round_id: id } },
          body: { pick, odd },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, 'follow'] }),
  })
}

/** A dial taught by rounds: soft to heavy or calm to energetic (which everyone has), or one
 * of the server's own by its slug. */
export type SonicDial = string
export type OwnDial = Schemas['SonicOwnDialOut']
export type AnalyserSettings = Schemas['SonicAnalyserOut']

/** What's asked of the analyser, and how many tracks are at each level (admins). */
export function useAnalyser(enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', 'analyser'],
    queryFn: () => unwrap(api.GET('/api/sonic/analyser')),
    enabled,
  })
}

export function useChooseAnalyser() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['SonicAnalyserIn']) => unwrap(api.PUT('/api/sonic/analyser', { body })),
    onSuccess: (data) => qc.setQueryData(['sonic', 'analyser'], data),
  })
}

/** The models each kind of numbers is held by, and which the app goes by (admins). */
export function useSonicModels() {
  return useQuery({
    queryKey: ['sonic', 'models'],
    queryFn: () => unwrap(api.GET('/api/sonic/analyser/models')),
  })
}

export function useChooseSonicModel() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['SonicModelIn']) => unwrap(api.PUT('/api/sonic/analyser/models', { body })),
    onSuccess: (data) => qc.setQueryData(['sonic', 'models'], data),
  })
}

/** The dials the server's owner has made up. */
export function useOwnDials(serverId: number) {
  return useQuery({
    queryKey: ['sonic', serverId, 'dials'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic/dials', { params: { path: { server_id: serverId } } })),
  })
}

export function useMakeOwnDial(serverId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['SonicOwnDialIn']) =>
      unwrap(api.POST('/api/servers/{server_id}/sonic/dials', { params: { path: { server_id: serverId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, 'dials'] }),
  })
}

export function useDropOwnDial(serverId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (slug: string) =>
      unwrap(api.DELETE('/api/servers/{server_id}/sonic/dials/{slug}', { params: { path: { server_id: serverId, slug } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, 'dials'] }),
  })
}

/** Throw away the answers to one of the listening tests (the likeness rounds, or a dial's),
 * to start it over. */
export function useStartOver(serverId: number, test: 'follow' | SonicDial) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      test === 'follow'
        ? unwrap(api.DELETE('/api/servers/{server_id}/sonic/follow', { params: { path: { server_id: serverId } } }))
        : unwrap(
            api.DELETE('/api/servers/{server_id}/sonic/heavier', { params: { path: { server_id: serverId }, query: { dial: test } } }),
          ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, test === 'follow' ? 'follow' : 'heavier'] }),
  })
}

export function useHeavierResults(serverId: number | undefined, dial: SonicDial, enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', serverId, 'heavier', dial],
    queryFn: () =>
      unwrap(api.GET('/api/servers/{server_id}/sonic/heavier', { params: { path: { server_id: serverId! }, query: { dial } } })),
    enabled: enabled && serverId !== undefined,
  })
}

/** A new pair for a dial (null: fewer than two analysed tracks). */
export function useNextHeavier(serverId: number, dial: SonicDial) {
  return useMutation({
    mutationFn: () =>
      unwrap(api.POST('/api/servers/{server_id}/sonic/heavier/next', { params: { path: { server_id: serverId }, query: { dial } } })),
  })
}

export function useAnswerHeavier(serverId: number) {
  return useMutation({
    mutationFn: ({ id, pick }: { id: number; pick: Schemas['SonicHeavierPickIn']['pick'] }) =>
      unwrap(
        api.POST('/api/servers/{server_id}/sonic/heavier/{round_id}', {
          params: { path: { server_id: serverId, round_id: id } },
          body: { pick },
        }),
      ),
  })
}

/** A track's dials along it, for the sound curve (beta): only asked for when the person has
 * turned the curve on; nothing for a track that hasn't been analysed. */
export function useSoundCurves(serverId: number | null | undefined, ratingKey: number | undefined) {
  const on = usePlayerSettings().sound_curve
  return useQuery({
    queryKey: ['sonic', serverId, 'curves', ratingKey],
    queryFn: async () => {
      const found = await api.GET('/api/servers/{server_id}/sonic/tracks/{rating_key}', {
        params: { path: { server_id: serverId!, rating_key: ratingKey! } },
      })
      return found.data?.curves ?? {}
    },
    enabled: on && ratingKey !== undefined && serverId !== null && serverId !== undefined,
    staleTime: 60 * 60_000,
    retry: false,
  }).data
}

/** What the analysis worked out about a track (nothing when it hasn't been analysed). */
export function useTrackSound(serverId: number, ratingKey: number) {
  return useQuery({
    queryKey: ['sonic', serverId, 'track', ratingKey],
    queryFn: async () => {
      const found = await api.GET('/api/servers/{server_id}/sonic/tracks/{rating_key}', {
        params: { path: { server_id: serverId, rating_key: ratingKey } },
      })
      return found.data ?? null
    },
    staleTime: 60 * 60_000,
    retry: false,
  }).data
}

/** The instruments the analysis listens for, and how many tracks it hears each in. */
export function useInstruments(serverId: number) {
  return useQuery({
    queryKey: ['sonic', serverId, 'instruments'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic/instruments', { params: { path: { server_id: serverId } } })),
  })
}

/** The tracks the analysis hears the most of an instrument in. */
export function useInstrumentTracks(serverId: number, name: string | null) {
  return useQuery({
    queryKey: ['sonic', serverId, 'instruments', name],
    queryFn: () =>
      unwrap(api.GET('/api/servers/{server_id}/sonic/instruments/{name}', { params: { path: { server_id: serverId, name: name! } } })),
    enabled: name !== null,
  })
}

/** Is it there? Ten seconds of a track, to say whether an instrument is heard in (null:
 * nothing left to ask about). */
export function useNextHear(serverId: number, name: string) {
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/servers/{server_id}/sonic/instruments/{name}/rounds/next', {
          params: { path: { server_id: serverId, name } },
        }),
      ),
  })
}

/** Whether you heard it; the answer says what the analysis had made of the stretch. */
export function useAnswerHear(serverId: number, name: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, heard }: { id: number; heard: boolean }) =>
      unwrap(
        api.POST('/api/servers/{server_id}/sonic/instruments/{name}/rounds/{round_id}', {
          params: { path: { server_id: serverId, name, round_id: id } },
          body: { heard },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, 'hear', name] }),
  })
}

/** How often the analysis and you agree about an instrument, so far. */
export function useHearResults(serverId: number, name: string | null) {
  return useQuery({
    queryKey: ['sonic', serverId, 'hear', name],
    queryFn: () =>
      unwrap(
        api.GET('/api/servers/{server_id}/sonic/instruments/{name}/rounds', { params: { path: { server_id: serverId, name: name! } } }),
      ),
    enabled: name !== null,
  })
}

/** Throw away your answers for an instrument. */
export function useHearStartOver(serverId: number, name: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(api.DELETE('/api/servers/{server_id}/sonic/instruments/{name}/rounds', { params: { path: { server_id: serverId, name } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, 'hear', name] }),
  })
}
