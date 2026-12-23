import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import type { Turns } from './parties'

export type SixDegrees = Schemas['SixDegreesOut']
export type SixDegreesRound = Schemas['SixDegreesRoundOut']
export type SixDegreesArtist = Schemas['SixDegreesArtistOut']
export type SixDegreesStep = Schemas['SixDegreesStepOut']
export type SixDegreesEnd = Schemas['SixDegreesEndOut']
export type SixDegreesLeaderboardRow = Schemas['SixDegreesLeaderboardRow']

/** Playing a bit of each artist as you reach them: a choice kept in this browser. */
export const MUSIC_KEY = 'six-degrees-music'
export const MUSIC = ['on', 'off'] as const

export type Direction = SixDegreesStep['direction']
/** Whether a click brought the goal nearer. */
export const DIRECTION_WORDS: Record<NonNullable<Direction>, string> = {
  closer: 'Closer',
  same: 'No closer',
  further: 'Further away',
}
export const RATINGS: Record<NonNullable<SixDegreesEnd['rating']>, string> = {
  amazing: 'Amazing',
  great: 'Great',
  decent: 'Decent',
  there: 'There in the end',
}

/** A round's end in a word or two. */
export function endHeadline(end: SixDegreesEnd): string {
  return end.outcome === 'reached' ? RATINGS[end.rating!] : end.outcome === 'gave_up' ? 'Given up' : 'Out of clicks'
}

/** Whether there's enough to play: artists with Sounds like artists of their own. */
export function useSixDegreesReady(libraryId: number) {
  return useQuery({
    queryKey: ['six-degrees', libraryId, 'ready'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/six-degrees', { params: { path: { library_id: libraryId } } })),
    staleTime: 5 * 60_000,
  })
}

/** A new game: five rounds, the first ready to play (the shortest ways stay on the server).
 * Taking turns: `each` rounds for each player, in turn. */
export function useStartSixDegrees(libraryId: number) {
  return useMutation({
    mutationFn: (turns: Turns | null = null) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/six-degrees', {
          params: { path: { library_id: libraryId } },
          body: turns ?? {},
        }),
      ),
  })
}

type Step =
  | { game: number; kind: 'move'; round: number; artist: number | null; ms: number }
  | { game: number; kind: 'undo' | 'give-up'; round: number }

/** A click (null: the time ran out), an undo, or giving up: the round as it stands after. */
export function useSixDegreesStep() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (step: Step) => {
      const params = { params: { path: { game_id: step.game } } }
      if (step.kind === 'move')
        return unwrap(
          api.POST('/api/six-degrees/{game_id}/moves', { ...params, body: { round: step.round, artist: step.artist, ms: step.ms } }),
        )
      if (step.kind === 'undo') return unwrap(api.POST('/api/six-degrees/{game_id}/undo', { ...params, body: { round: step.round } }))
      return unwrap(api.POST('/api/six-degrees/{game_id}/give-up', { ...params, body: { round: step.round } }))
    },
    onSuccess: (out) => {
      if (out.finished) void qc.invalidateQueries({ queryKey: out.scores ? ['parties'] : ['six-degrees', 'leaderboard'] })
    },
  })
}

export function useSixDegreesLeaderboard() {
  return useQuery({
    queryKey: ['six-degrees', 'leaderboard'],
    queryFn: () => unwrap(api.GET('/api/six-degrees/leaderboard')),
  })
}
