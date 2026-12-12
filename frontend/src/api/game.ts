import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError, unwrap, type Schemas } from './client'

export type GameMode = Schemas['GameCheckIn']['mode']
export type GameRound = Schemas['GameRoundOut']
export type GameSearchItem = Schemas['GameSearchItem']
export type GameStats = Schemas['GameStatsOut']

const gameKeys = {
  stats: ['game', 'stats'] as const,
  search: (libraryId: number, kind: GameMode, q: string, artist: number | null) => ['game', libraryId, 'search', kind, q, artist] as const,
}

// Rounds are prepared ahead (the next card's clip is made while this one plays): the same
// song is used when the card comes up.
const rounds = new Map<string, Promise<GameRound>>()

export function fetchRound(libraryId: number, mode: GameMode, ratingKey: number): Promise<GameRound> {
  const key = `${libraryId}:${mode}:${ratingKey}`
  let round = rounds.get(key)
  if (!round) {
    const get = () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/game/round', {
          params: { path: { library_id: libraryId }, query: { mode, rating_key: ratingKey } },
        }),
      )
    // A hiccup (the server busy making clips, a dropped connection) gets one more try.
    round = get().catch(async (e: unknown) => {
      if (e instanceof ApiError && e.status < 500) throw e
      await new Promise((r) => setTimeout(r, 1500))
      return get()
    })
    round.catch(() => rounds.delete(key))
    rounds.set(key, round)
    if (rounds.size > 50) rounds.delete(rounds.keys().next().value!)
  }
  return round
}

export function useGameSearch(libraryId: number, kind: GameMode, q: string, artist: number | null, enabled: boolean) {
  return useQuery({
    queryKey: gameKeys.search(libraryId, kind, q, artist),
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/game/search', {
          params: { path: { library_id: libraryId }, query: { kind, q, artist: artist ?? undefined } },
        }),
      ),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
}

export function checkGuess(libraryId: number, mode: GameMode, target: number, guess: number, guessKind?: GameMode) {
  return unwrap(
    api.POST('/api/libraries/{library_id}/game/check', {
      params: { path: { library_id: libraryId } },
      body: { mode, target, guess, guess_kind: guessKind ?? null },
    }),
  )
}

/** Add the card's artist's five most popular songs to the game playlist in Plex. */
export function useAddToGamePlaylist(libraryId: number) {
  return useMutation({
    mutationFn: (body: { mode: GameMode; target: number }) =>
      unwrap(api.POST('/api/libraries/{library_id}/game/playlist', { params: { path: { library_id: libraryId } }, body })),
  })
}

export function useGamePlaylists(libraryId: number | null) {
  return useQuery({
    queryKey: ['game', libraryId, 'playlists'],
    enabled: libraryId !== null,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/game/playlists', { params: { path: { library_id: libraryId! } } })),
    staleTime: 60_000,
  })
}

export function useGameStats() {
  return useQuery({ queryKey: gameKeys.stats, queryFn: () => unwrap(api.GET('/api/game/stats')) })
}

export function useRecordResult() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['GameResultIn']) => unwrap(api.POST('/api/game/results', { body })),
    onSuccess: (row) => qc.setQueryData<GameStats[]>(gameKeys.stats, (old) => [...(old ?? []).filter((s) => s.mode !== row.mode), row]),
  })
}

// A song to listen to while rating a card (prepared ahead, like game rounds).
const samples = new Map<string, Promise<GameRound>>()

export function fetchSample(libraryId: number, mode: GameMode, ratingKey: number): Promise<GameRound> {
  const key = `${libraryId}:${mode}:${ratingKey}`
  let sample = samples.get(key)
  if (!sample) {
    sample = unwrap(
      api.GET('/api/libraries/{library_id}/rate/sample', {
        params: { path: { library_id: libraryId }, query: { mode, rating_key: ratingKey } },
      }),
    )
    sample.catch(() => samples.delete(key))
    samples.set(key, sample)
    if (samples.size > 50) samples.delete(samples.keys().next().value!)
  }
  return sample
}

export type LeaderboardRow = Schemas['LeaderboardRow']

export function useLeaderboard(mode: GameMode | null) {
  return useQuery({
    queryKey: ['game', 'leaderboard', mode],
    queryFn: () => unwrap(api.GET('/api/game/leaderboard', { params: { query: { mode: mode ?? undefined } } })),
    placeholderData: keepPreviousData,
  })
}
