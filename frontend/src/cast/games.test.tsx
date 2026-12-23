import { act } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import type { TvQuiz } from '../player/tvGame'
import { show } from './games'

// The game on a Chromecast: the TV window's view, with the pictures it was sent.
afterEach(() => (document.body.innerHTML = ''))

const quiz: TvQuiz = {
  game: 'quiz',
  libraryId: 5,
  number: 3,
  of: 10,
  level: 'Medium',
  score: 380,
  question: {
    kind: 'cover',
    prompt: 'Whose album is this?',
    quote: null,
    picture: '/library/metadata/9/thumb/1',
    choices: [{ label: 'Portishead' }, { label: 'Massive Attack' }, { label: 'Tricky' }, { label: 'Morcheeba' }],
  } as TvQuiz['question'],
  choices: ['open', 'open', 'open', 'open'],
  verdict: null,
  clock: { startedAt: 1_000_000, seconds: 20 },
  over: null,
  party: null,
}

it('shows the game with its signed pictures, and nothing once it’s over', async () => {
  const el = document.createElement('div')
  document.body.append(el)
  await act(async () =>
    show(el, { view: quiz, pictures: { '/library/metadata/9/thumb/1': 'https://music.example.com/api/cast/p/t' }, sentAt: Date.now() }),
  )
  expect(el.textContent).toContain('Whose album is this?')
  expect(el.textContent).toContain('Massive Attack')
  expect(el.querySelector('img')?.getAttribute('src')).toBe('https://music.example.com/api/cast/p/t?size=1200')
  await act(async () => show(el, { view: null, pictures: {}, sentAt: Date.now() }))
  expect(el.textContent).toBe('')
})
