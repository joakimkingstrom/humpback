import { expect, it } from 'vitest'
import { choiceStates, verdict, type QuizAnswer } from '../api/quiz'
import { clockElapsed, clockFrom } from './tvGame'

it('turns this window’s countdown into a clock any window can count from', () => {
  // Shown 4 s ago by this window's own clock: started 4 s ago on the wall clock.
  const clock = clockFrom(1000, 20, 5000, 1_700_000_000_000)
  expect(clock).toEqual({ startedAt: 1_699_999_996_000, seconds: 20 })
  expect(clockElapsed(clock, 1_700_000_001_500)).toBe(5.5)
  expect(clockElapsed(clock, 1_699_999_990_000)).toBe(0) // (never before it started)
})

it('gives no answer away before the question is answered', () => {
  expect(choiceStates(4, undefined, null)).toEqual(['open', 'open', 'open', 'open'])
  expect(choiceStates(4, 2, null)).toEqual(['open', 'open', 'chosen', 'open'])
  const wrong = { correct: false, answer: 1, points: 0, score: 0, finished: false } as QuizAnswer
  expect(choiceStates(4, 2, wrong)).toEqual(['other', 'right', 'wrong', 'other'])
  expect(choiceStates(4, null, wrong)).toEqual(['other', 'right', 'other', 'other'])
  expect(verdict(wrong, 2, false)).toEqual({ text: 'Not that one', tone: 'danger' })
  expect(verdict(wrong, null, false).text).toBe('Out of time')
  expect(verdict(wrong, null, true).text).toBe('Skipped')
  expect(verdict({ ...wrong, correct: true, points: 160 }, 1, false)).toEqual({ text: 'Right: 160 points', tone: 'ok' })
})
