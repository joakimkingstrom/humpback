import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import { usePlayerSettings } from './hooks'

export type SonicKind = 'effnet_track' | 'effnet' | 'clap'
export type SonicTrack = Schemas['SonicRoundTrackOut']
export type HeavierRound = Schemas['SonicHeavierRoundOut']
export type HearRound = Schemas['SonicHearRoundOut']
export type HearResults = Schemas['SonicHearResultOut']

/** How much of the library our own sonic analysis covers. */
export function useSonicStatus(libraryId: number | undefined) {
  return useQuery({
    queryKey: ['sonic', libraryId, 'status'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/sonic', { params: { path: { library_id: libraryId! } } })),
    enabled: libraryId !== undefined,
  })
}

/** Whether the library's tracks have their sound analysed: what the DJs and the sound dials
 * go by. Without it the server leaves them out (a station plays on without them); while it's
 * not known yet, taken as there. */
export function useAnalysed(libraryId: number | null | undefined): boolean {
  return useSonicStatus(libraryId ?? undefined).data?.analysed ?? true
}

/** Whether a dial shows on the DJ button (a playing station's dials), for everyone here
 * (owner). */
export function useShowOnTuner(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ dial, shown }: { dial: string; shown: boolean }) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/sonic/tuner/{dial}', { params: { path: { library_id: libraryId, dial } }, body: { shown } }),
      ),
    onSuccess: (hidden) =>
      qc.setQueryData(['sonic', libraryId, 'status'], (old: Schemas['SonicStatusOut'] | undefined) =>
        old ? { ...old, tuner_hidden: hidden } : old,
      ),
  })
}

/** The words at a dial's two ends, for everyone here (owner): empty puts back the dial's own. */
export function useNameDialEnds(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ dial, low, high }: { dial: string; low: string; high: string }) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/sonic/words/{dial}', {
          params: { path: { library_id: libraryId, dial } },
          body: { low: low.trim() || null, high: high.trim() || null },
        }),
      ),
    onSuccess: (words) =>
      qc.setQueryData(['sonic', libraryId, 'status'], (old: Schemas['SonicStatusOut'] | undefined) =>
        old ? { ...old, dial_words: words } : old,
      ),
  })
}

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
export function useOwnDials(libraryId: number) {
  return useQuery({
    queryKey: ['sonic', libraryId, 'dials'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/sonic/dials', { params: { path: { library_id: libraryId } } })),
  })
}

export function useMakeOwnDial(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['SonicOwnDialIn']) =>
      unwrap(api.POST('/api/libraries/{library_id}/sonic/dials', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', libraryId, 'dials'] }),
  })
}

export function useDropOwnDial(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (slug: string) =>
      unwrap(api.DELETE('/api/libraries/{library_id}/sonic/dials/{slug}', { params: { path: { library_id: libraryId, slug } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', libraryId, 'dials'] }),
  })
}

/** Throw away the answers to one of the listening tests (the likeness rounds, or a dial's),
 * to start it over. */
export function useStartOver(libraryId: number, test: 'follow' | SonicDial) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      test === 'follow'
        ? unwrap(api.DELETE('/api/libraries/{library_id}/sonic/follow', { params: { path: { library_id: libraryId } } }))
        : unwrap(
            api.DELETE('/api/libraries/{library_id}/sonic/heavier', { params: { path: { library_id: libraryId }, query: { dial: test } } }),
          ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', libraryId, test === 'follow' ? 'follow' : 'heavier'] }),
  })
}

export function useHeavierResults(libraryId: number | undefined, dial: SonicDial, enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', libraryId, 'heavier', dial],
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/sonic/heavier', { params: { path: { library_id: libraryId! }, query: { dial } } })),
    enabled: enabled && libraryId !== undefined,
  })
}

/** A new pair for a dial (null: fewer than two analysed tracks). */
export function useNextHeavier(libraryId: number, dial: SonicDial) {
  return useMutation({
    mutationFn: () =>
      unwrap(api.POST('/api/libraries/{library_id}/sonic/heavier/next', { params: { path: { library_id: libraryId }, query: { dial } } })),
  })
}

export function useAnswerHeavier(libraryId: number) {
  return useMutation({
    mutationFn: ({ id, pick }: { id: number; pick: Schemas['SonicHeavierPickIn']['pick'] }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/sonic/heavier/{round_id}', {
          params: { path: { library_id: libraryId, round_id: id } },
          body: { pick },
        }),
      ),
  })
}

/** A track's dials along it, for the sound curve (beta): only asked for when the person has
 * turned the curve on; nothing for a track that hasn't been analysed. */
export function useSoundCurves(libraryId: number | null | undefined, itemKey: number | undefined) {
  const on = usePlayerSettings().sound_curve
  return useQuery({
    queryKey: ['sonic', libraryId, 'curves', itemKey],
    queryFn: async () => {
      const found = await api.GET('/api/libraries/{library_id}/sonic/tracks/{item_key}', {
        params: { path: { library_id: libraryId!, item_key: itemKey! } },
      })
      return found.data?.curves ?? {}
    },
    enabled: on && itemKey !== undefined && libraryId !== null && libraryId !== undefined,
    staleTime: 60 * 60_000,
    retry: false,
  }).data
}

/** What the analysis worked out about a track (nothing when it hasn't been analysed). */
export function useTrackSound(libraryId: number, itemKey: number) {
  return useQuery({
    queryKey: ['sonic', libraryId, 'track', itemKey],
    queryFn: async () => {
      const found = await api.GET('/api/libraries/{library_id}/sonic/tracks/{item_key}', {
        params: { path: { library_id: libraryId, item_key: itemKey } },
      })
      return found.data ?? null
    },
    staleTime: 60 * 60_000,
    retry: false,
  }).data
}

/** The instruments the analysis listens for, and how many tracks it hears each in. */
export function useInstruments(libraryId: number) {
  return useQuery({
    queryKey: ['sonic', libraryId, 'instruments'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/sonic/instruments', { params: { path: { library_id: libraryId } } })),
  })
}

/** The tracks the analysis hears the most of an instrument in. */
export function useInstrumentTracks(libraryId: number, name: string | null) {
  return useQuery({
    queryKey: ['sonic', libraryId, 'instruments', name],
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/sonic/instruments/{name}', { params: { path: { library_id: libraryId, name: name! } } })),
    enabled: name !== null,
  })
}

/** Is it there? Ten seconds of a track, to say whether an instrument is heard in (null:
 * nothing left to ask about). */
export function useNextHear(libraryId: number, name: string) {
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/libraries/{library_id}/sonic/instruments/{name}/rounds/next', {
          params: { path: { library_id: libraryId, name } },
        }),
      ),
  })
}

/** Whether you heard it; the answer says what the analysis had made of the stretch. */
export function useAnswerHear(libraryId: number, name: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, heard }: { id: number; heard: boolean }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/sonic/instruments/{name}/rounds/{round_id}', {
          params: { path: { library_id: libraryId, name, round_id: id } },
          body: { heard },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', libraryId, 'hear', name] }),
  })
}

/** How often the analysis and you agree about an instrument, so far. */
export function useHearResults(libraryId: number, name: string | null) {
  return useQuery({
    queryKey: ['sonic', libraryId, 'hear', name],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/sonic/instruments/{name}/rounds', {
          params: { path: { library_id: libraryId, name: name! } },
        }),
      ),
    enabled: name !== null,
  })
}

/** Throw away your answers for an instrument. */
export function useHearStartOver(libraryId: number, name: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.DELETE('/api/libraries/{library_id}/sonic/instruments/{name}/rounds', { params: { path: { library_id: libraryId, name } } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', libraryId, 'hear', name] }),
  })
}
