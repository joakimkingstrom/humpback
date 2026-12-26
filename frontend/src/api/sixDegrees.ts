import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import type { Turns } from './parties'

export type SixDegrees = Schemas['SixDegreesOut']
export type SixDegreesRound = Schemas['SixDegreesRoundOut']
export type SixDegreesArtist = Schemas['SixDegreesArtistOut']
export type SixDegreesStep = Schemas['SixDegreesStepOut']
export type SixDegreesEnd = Schemas['SixDegreesEndOut']
export type SixDegreesLeaderboardRow = Schemas['SixDegreesLeaderboardRow']
export type SixDegreesLevel = SixDegrees['level']

/** The levels: how many choices a step shows, how many backsies a round has, and how long and
 * how familiar the ways are. */
export const DEGREES_LEVELS: [SixDegreesLevel, string][] = [
  ['easy', 'Easy'],
  ['medium', 'Medium'],
  ['hard', 'Hard'],
]
export const DEGREES_LEVEL_HELP: Record<SixDegreesLevel, string> = {
  easy: 'Three choices at each step and three backsies a round, on short ways between artists you know well. Up to 250 points a round.',
  medium: 'Four choices at each step and two backsies a round, on longer ways. Up to 375 points a round.',
  hard: 'Six choices at each step and one backsy a round, on the longest ways, between less familiar artists. Up to 500 points a round.',
}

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

/** A new game at a level: five rounds, the first ready to play (the shortest ways stay on the
 * server). Taking turns: `each` rounds for each player, in turn. */
export function useStartSixDegrees(libraryId: number) {
  return useMutation({
    mutationFn: ({ level, turns }: { level: SixDegreesLevel; turns: Turns | null }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/six-degrees', {
          params: { path: { library_id: libraryId } },
          body: { level, ...turns },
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
