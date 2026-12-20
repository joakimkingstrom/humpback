import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })

const QUIZ = {
  id: 7,
  level: 'hard',
  seconds: 20,
  count: 2,
  questions: [
    {
      kind: 'members',
      prompt: 'Who has been a member of Portishead?',
      quote: null,
      picture: '/thumb/101',
      choices: [
        { label: 'Thom Yorke', photo: '/api/band-member-photos/a' },
        { label: 'Beth Gibbons', photo: null },
        { label: 'Liam Gallagher', photo: null },
        { label: 'Jarvis Cocker', photo: null },
      ],
    },
    {
      kind: 'country',
      prompt: 'Where are Radiohead from?',
      quote: null,
      picture: null,
      choices: [
        { label: 'SE', country: 'SE' },
        { label: 'GB', country: 'GB' },
        { label: 'US', country: 'US' },
        { label: 'NO', country: 'NO' },
      ],
    },
  ],
}
const ANSWERS = [1, 1]
const NUMBER_ONE = {
  kind: 'number_one',
  prompt: 'Which track was number one on the UK singles chart on 4 July 1976?',
  quote: null,
  picture: null,
  choices: [
    { label: 'Young Hearts Run Free', sub: 'Candi Staton' },
    { label: 'Bohemian Rhapsody', sub: 'Queen' },
    { label: 'Heart of Glass', sub: 'Blondie' },
    { label: 'Don’t Go Breaking My Heart', sub: 'Elton John & Kiki Dee' },
  ],
}
const ADAPTIVE = {
  id: 8,
  level: 'adaptive',
  seconds: 20,
  count: 2,
  skill: 0.4,
  questions: [
    {
      kind: 'cover',
      prompt: 'Whose album is this?',
      quote: null,
      picture: '/thumb/200',
      choices: [{ label: 'Blur' }, { label: 'Pulp' }, { label: 'Radiohead' }, { label: 'Suede' }],
    },
  ],
}
let started: unknown[]
let answered: { question: number; choice: number | null; ms: number }[]
let board: unknown[]

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  started = []
  answered = []
  board = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/libraries')
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
          },
        ])
      if (url.pathname === '/api/libraries/1/sync') return json({ active: null, last: { status: 'succeeded' }, counts: {} })
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', preferences: {} })
      if (url.pathname === '/api/libraries/1/quiz/kinds')
        return json([
          { kind: 'members', have: 2, need: 4 },
          { kind: 'album_year', have: 120, need: 8 },
          { kind: 'lyrics', have: 0, need: 8 },
          { kind: 'country', have: 14, need: 4 },
          { kind: 'started', have: 30, need: 4 },
        ])
      if (url.pathname === '/api/libraries/1/quiz' && input.method === 'POST') {
        const body = await input.json()
        started.push(body)
        return json(body.level === 'adaptive' ? ADAPTIVE : QUIZ, 201)
      }
      if (url.pathname === '/api/quiz/8/answers') {
        const body = await input.json()
        answered.push(body)
        return json(
          body.question === 0
            ? { correct: true, answer: 2, points: 190, score: 190, finished: false, next: NUMBER_ONE, skill: 0.45 }
            : { correct: true, answer: 0, points: 180, score: 370, finished: true, next: null, skill: 0.5 },
        )
      }
      if (url.pathname === '/api/quiz/7/answers') {
        const body = await input.json()
        answered.push(body)
        const correct = body.choice === ANSWERS[body.question]
        const points = correct ? 190 : 0
        const score = answered.reduce((sum, a) => sum + (a.choice === ANSWERS[a.question] ? 190 : 0), 0)
        const finished = body.question === QUIZ.questions.length - 1
        if (finished)
          board = [
            {
              user_id: 1,
              username: 'me',
              thumb_url: null,
              you: true,
              points: score,
              games: 1,
              correct: 1,
              questions: 2,
              best_score: score,
              last_score: score,
              last_played_at: new Date().toISOString(),
            },
          ]
        return json({ correct, answer: ANSWERS[body.question], points, score, finished })
      }
      if (url.pathname === '/api/quiz/leaderboard') return json(board)
      if (url.pathname === '/api/game/stats')
        return json([{ mode: 'album', rounds: 12, correct: 9, points: 1234, best_streak: 5, streak: 0 }])
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('plays a game of the quiz at the level chosen, and shows the score', async () => {
  const { GamesPage } = await import('./GamesPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/games']}>
        <GamesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  // What it asks about: lyrics and band members wait for more.
  const kinds = await screen.findByRole('list', { name: 'What it asks about' })
  expect(
    within(kinds)
      .getAllByRole('listitem')
      .map((li) => li.textContent),
  ).toEqual(['Band members', 'Albums and years', 'Lyrics', 'Where artists are from', 'Years active'])
  expect(await screen.findByText('No scores yet.')).toBeTruthy()

  fireEvent.click(screen.getAllByRole('button', { name: 'Hard' })[0])
  fireEvent.click(screen.getByRole('button', { name: 'Start the quiz' }))
  await waitFor(() => expect(started).toEqual([{ level: 'hard' }]))
  expect(localStorage.getItem('quiz-level')).toContain('hard')

  // The first question: right.
  await screen.findByRole('region', { name: 'Question 1 of 2' })
  expect(screen.getByRole('heading', { name: 'Who has been a member of Portishead?' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /Beth Gibbons/ }))
  expect(await screen.findByText('Right: 190 points')).toBeTruthy()
  expect(answered[0]).toMatchObject({ question: 0, choice: 1 })

  // The second, by key: wrong, and the right one shows.
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  await screen.findByRole('region', { name: 'Question 2 of 2' })
  expect(screen.getByRole('button', { name: /United Kingdom/ })).toBeTruthy()
  fireEvent.keyDown(window, { key: '3' })
  await waitFor(() => expect(answered[1]).toMatchObject({ question: 1, choice: 2 }))

  // The last answer shows too; then the score, and on the scores after.
  fireEvent.click(await screen.findByRole('button', { name: 'Your score' }))
  const end = await screen.findByRole('region', { name: 'Your score' })
  expect(within(end).getByText('190')).toBeTruthy()
  expect(within(end).getByText('1 of 2 right')).toBeTruthy()
  fireEvent.click(within(end).getByRole('button', { name: 'Back to Games' }))
  const scores = await screen.findByRole('region', { name: 'The quiz’s scores' })
  await waitFor(() => expect(within(scores).getByText('me')).toBeTruthy())
  expect(within(scores).getByText('50% of 2')).toBeTruthy()
})

it('plays an adaptive game: a question at a time, the cover clearing, and the level', async () => {
  const { GamesPage } = await import('./GamesPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/games']}>
        <GamesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.click((await screen.findAllByRole('button', { name: 'Adaptive' }))[0])
  fireEvent.click(screen.getByRole('button', { name: 'Start the quiz' }))
  await waitFor(() => expect(started).toEqual([{ level: 'adaptive' }]))

  const first = await screen.findByRole('region', { name: 'Question 1 of 2' })
  expect(within(first).getByText(/Level 40/)).toBeTruthy()
  const cover = within(first).getByRole('img', { name: 'An album cover' })
  expect(cover.style.filter).toMatch(/^blur\(2\d(\.\d)?px\)$/) // blurred as it starts
  fireEvent.click(within(first).getByRole('button', { name: /Radiohead/ }))
  expect(await screen.findByText('Right: 190 points')).toBeTruthy()
  expect(cover.style.filter).toBe('') // whole once answered

  // The next question came with the answer.
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  const second = await screen.findByRole('region', { name: 'Question 2 of 2' })
  expect(within(second).getByText(/Level 45/)).toBeTruthy()
  expect(within(second).getByRole('heading', { name: NUMBER_ONE.prompt })).toBeTruthy()
  fireEvent.click(within(second).getByRole('button', { name: /Young Hearts Run Free/ }))
  fireEvent.click(await screen.findByRole('button', { name: 'Your score' }))

  const end = await screen.findByRole('region', { name: 'Your score' })
  expect(within(end).getByText('370')).toBeTruthy()
  expect(end.textContent).toContain('Your level: 50, from 40')
})

it('skips a question: the answer shows, and the next waits for Next unless it moves on by itself', async () => {
  const { GamesPage } = await import('./GamesPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/games']}>
        <GamesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.click(await screen.findByRole('button', { name: 'Start the quiz' }))
  const first = await screen.findByRole('region', { name: 'Question 1 of 2' })
  fireEvent.click(within(first).getByRole('button', { name: 'Skip' }))
  expect(await within(first).findByText('Skipped')).toBeTruthy()
  expect(answered[0]).toMatchObject({ question: 0, choice: null })
  expect(within(first).getByRole('button', { name: /Beth Gibbons/ }).className).toContain('border-ok') // the answer
  expect(within(first).queryByRole('button', { name: 'Skip' })).toBeNull()
  // It waits for Next.
  await new Promise((r) => setTimeout(r, 2600))
  expect(screen.getByRole('region', { name: 'Question 1 of 2' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByRole('region', { name: 'Question 2 of 2' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /United Kingdom/ }))
  fireEvent.click(await screen.findByRole('button', { name: 'Your score' }))
  expect(await screen.findByRole('region', { name: 'Your score' })).toBeTruthy()

  // Moving on by itself, chosen on the Games page.
  fireEvent.click(screen.getByRole('button', { name: 'Back to Games' }))
  fireEvent.click(await screen.findByRole('switch', { name: 'Move on by itself' }))
  expect(localStorage.getItem('quiz-move-on')).toBe('on')
  fireEvent.click(screen.getByRole('button', { name: 'Start the quiz' }))
  fireEvent.click(within(await screen.findByRole('region', { name: 'Question 1 of 2' })).getByRole('button', { name: /Beth Gibbons/ }))
  expect(await screen.findByRole('region', { name: 'Question 2 of 2' }, { timeout: 4000 })).toBeTruthy()
}, 15_000)

it('opens Guess the intro from its card, with your points in each mode', async () => {
  const { GamesPage } = await import('./GamesPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/games']}>
        <GamesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const points = await screen.findByRole('list', { name: 'Your points' })
  expect(points.textContent).toBe('Albums1,234 points · best streak 5')
  expect(screen.getByRole('link', { name: 'Play Guess the intro' }).getAttribute('href')).toBe('/play/games/intro')
})
