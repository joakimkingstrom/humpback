import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import type { Turns } from './parties'

export type QuizLevel = Schemas['QuizIn']['level']
export type QuizKind = Schemas['QuizKindOut']['kind']
export type Quiz = Schemas['QuizOut']
export type QuizQuestion = Schemas['QuizQuestionOut']
export type QuizChoice = Schemas['QuizChoiceOut']
export type QuizAnswer = Schemas['QuizAnswerOut']
export type CoverMaskOf = Schemas['QuizMaskOut']

/** The newer kinds of question this app can show (the server asks them only of apps that say so). */
const NEWER = ['names', 'life', 'released', 'backwards', 'tracklist', 'covers', 'originals', 'next_line', 'longest', 'history']

/** Kinds whose choices' pictures are albums' covers (the others' are people: round). */
export const SQUARE = new Set<QuizKind>(['album_year', 'cover', 'covers', 'lyrics', 'tracklist'])
export type QuizLeaderboardRow = Schemas['QuizLeaderboardRow']

export const LEVELS: [QuizLevel, string][] = [
  ['easy', 'Easy'],
  ['medium', 'Medium'],
  ['hard', 'Hard'],
  ['adaptive', 'Adaptive'],
]

/** Moving on to the next question by itself (after the answer shows), or on Next: a choice
 * kept in this browser. */
export const MOVE_ON_KEY = 'quiz-move-on'
export const MOVE_ON = ['off', 'on'] as const

export function levelName(level: QuizLevel): string {
  return LEVELS.find(([l]) => l === level)?.[1] ?? level
}

/** How each choice shows: before the answer, only the one picked stands out; after it, the
 * right one, and the one picked if it was wrong. (The answer comes from the server only once
 * the question is answered.) */
export type ChoiceState = 'open' | 'chosen' | 'right' | 'wrong' | 'other'
export function choiceStates(count: number, chosen: number | null | undefined, result: QuizAnswer | null): ChoiceState[] {
  return Array.from({ length: count }, (_, i) =>
    result === null ? (chosen === i ? 'chosen' : 'open') : i === result.answer ? 'right' : chosen === i ? 'wrong' : 'other',
  )
}

/** A cover in pieces: where each is once `done` of them have gone home, each changing places
 * with the one that was there. `order`: where each starts. */
export function placesAt(order: number[], done: number): number[] {
  const places = [...order]
  for (let home = 0; home < done; home++) {
    const there = places.indexOf(home)
    places[there] = places[home]
    places[home] = home
  }
  return places
}

/** A question's sound (a track's intro, backwards), by its place in the game. */
export function questionSound(game: number, question: number): string {
  return `/api/quiz/${game}/questions/${question}/sound.m4a`
}

/** What an answer was, in a word or two. */
export function verdict(
  result: QuizAnswer,
  chosen: number | null | undefined,
  skipped: boolean,
): { text: string; tone: 'ok' | 'danger' | 'muted' } {
  if (result.correct) return { text: `Right: ${result.points} points`, tone: 'ok' }
  if (skipped) return { text: 'Skipped', tone: 'muted' }
  return { text: chosen === null ? 'Out of time' : 'Not that one', tone: 'danger' }
}

/** Each kind of question: what there is to ask about, and what it needs first. */
export function useQuizKinds(libraryId: number) {
  return useQuery({
    queryKey: ['quiz', libraryId, 'kinds'],
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/quiz/kinds', { params: { path: { library_id: libraryId }, query: { newer: NEWER } } })),
    staleTime: 5 * 60_000,
  })
}

/** A new game: ten questions at the level chosen (their answers stay on the server). An
 * adaptive game comes with its first question; each answer brings the next. Taking turns:
 * `each` questions for each player, in turn. */
export function useStartQuiz(libraryId: number) {
  return useMutation({
    mutationFn: ({ level, turns = null }: { level: QuizLevel; turns?: Turns | null }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/quiz', {
          params: { path: { library_id: libraryId } },
          body: { level, newer: NEWER, ...(turns ?? {}) },
        }),
      ),
  })
}

/** One answer (None: the time ran out): whether it was right, and the right one. */
export function useAnswerQuiz() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ game, ...body }: { game: number; question: number; choice: number | null; ms: number }) =>
      unwrap(api.POST('/api/quiz/{game_id}/answers', { params: { path: { game_id: game } }, body })),
    onSuccess: (out) => {
      if (out.finished) void qc.invalidateQueries({ queryKey: out.scores ? ['parties'] : ['quiz', 'leaderboard'] })
    },
  })
}

export function useQuizLeaderboard(level: QuizLevel | null) {
  return useQuery({
    queryKey: ['quiz', 'leaderboard', level],
    queryFn: () => unwrap(api.GET('/api/quiz/leaderboard', { params: { query: { level: level ?? undefined } } })),
    placeholderData: keepPreviousData,
  })
}
