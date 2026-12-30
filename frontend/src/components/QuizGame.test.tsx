import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import type { Quiz, QuizQuestion } from '../api/quiz'
import type { TvQuiz } from '../player/tvGame'
import { QuizGame } from './QuizGame'
import { TvGameView } from './TvGame'

const COVERS = {
  kind: 'covers',
  prompt: 'Which is the cover of Dummy by Portishead?',
  quote: null,
  picture: null,
  mask: { way: 'squares', amount: 4, order: Array.from({ length: 16 }, (_, i) => i), x: 0.5, y: 0.5 },
  choices: [1, 2, 3, 4].map((n) => ({ label: `Cover ${n}`, picture: `/covered/${n}`, whole: `/thumb/${n}` })),
} as unknown as QuizQuestion

/** The pictures on the page, by their paths in the library. */
const shown = () => [...document.querySelectorAll('img')].map((img) => new URL(img.src).searchParams.get('path'))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('asks which of four covers it is: all hidden the same way, and whole once answered', async () => {
  const answered: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      answered.push(await input.json())
      return new Response(JSON.stringify({ correct: true, answer: 2, points: 150, score: 150, finished: true }), {
        headers: { 'content-type': 'application/json' },
      })
    }),
  )
  const quiz = { id: 5, level: 'easy', seconds: 20, count: 1, questions: [COVERS] } as unknown as Quiz
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <QuizGame libraryId={1} quiz={quiz} onAgain={() => undefined} onClose={() => undefined} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(screen.getByRole('heading', { name: 'Which is the cover of Dummy by Portishead?' })).toBeTruthy()
  expect(screen.getAllByTestId('cover-squares')).toHaveLength(4)
  // Its words are hidden till it's answered.
  expect(shown()).toEqual(['/covered/1', '/covered/2', '/covered/3', '/covered/4'])
  fireEvent.click(screen.getByRole('button', { name: 'Cover 3' }))
  await waitFor(() => expect(answered).toMatchObject([{ question: 0, choice: 2 }]))
  expect(await screen.findByText('Right: 150 points')).toBeTruthy()
  expect(screen.queryByTestId('cover-squares')).toBeNull()
  expect(shown()).toEqual(['/thumb/1', '/thumb/2', '/thumb/3', '/thumb/4'])
})

it('shows the four covers big on the TV, with their numbers', () => {
  const view: TvQuiz = {
    game: 'quiz',
    libraryId: 1,
    number: 1,
    of: 10,
    level: 'Easy',
    score: 0,
    question: COVERS,
    choices: ['open', 'open', 'open', 'open'],
    verdict: null,
    clock: { startedAt: Date.now(), seconds: 20 },
    over: null,
    party: null,
  }
  const { rerender } = render(<TvGameView view={view} />)
  expect(screen.getAllByTestId('cover-squares')).toHaveLength(4)
  expect(screen.getByRole('img', { name: 'Cover 4' }).textContent).toBe('4')
  expect(shown()[0]).toBe('/covered/1')
  rerender(<TvGameView view={{ ...view, clock: null, choices: ['other', 'right', 'wrong', 'other'] }} />)
  expect(screen.queryByTestId('cover-squares')).toBeNull()
  expect(shown()[0]).toBe('/thumb/1')
  expect(screen.getByRole('img', { name: 'Cover 2' })).toHaveAttribute('data-state', 'right')
})
