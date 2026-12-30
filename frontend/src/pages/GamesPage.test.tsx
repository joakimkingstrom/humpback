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
const NEWER = ['names', 'life', 'released', 'backwards', 'tracklist', 'covers', 'originals', 'next_line', 'longest', 'history']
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
const artist = (key: number, title: string) => ({ key, title, thumb: null })
const [A, B, D, X, E, F, G] = [
  artist(1, 'Alabama Shakes'),
  artist(2, 'Black Pumas'),
  artist(4, 'Son Little'),
  artist(9, 'Kyuss'),
  artist(5, 'Bruce Springsteen'),
  artist(6, 'Madonna'),
  artist(7, 'Lily Allen'),
]
const round = (number: number, start: typeof A, goal: typeof A, path: (typeof A)[], choices: (typeof A)[], clicks: number, undos = 0) => ({
  number,
  start,
  goal,
  path,
  choices,
  clicks,
  undos,
})
const DEGREES = {
  id: 3,
  level: 'hard',
  rounds: 2,
  seconds: 30,
  backsies: 1,
  most_clicks: 12,
  round: round(0, A, D, [A], [B, X], 0),
}
let started: unknown[]
let answered: { question: number; choice: number | null; ms: number }[]
let board: unknown[]
let steps: { url: string; body: Record<string, unknown> }[]
let degreesBoard: unknown[]

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  started = []
  answered = []
  board = []
  steps = []
  degreesBoard = []
  // (jsdom plays nothing.)
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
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
        if (body.players) return json({ ...QUIZ, id: 9, count: 2, players: body.players }, 201)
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
      if (url.pathname === '/api/quiz/9/answers') {
        // Taking turns: Sam has the first question, Alex the second.
        const body = await input.json()
        answered.push(body)
        const correct = body.choice === ANSWERS[body.question]
        const points = correct ? 190 : 0
        const scores = [0, 0]
        answered.forEach((a, i) => (scores[i % 2] += a.choice === ANSWERS[a.question] ? 190 : 0))
        return json({
          correct,
          answer: ANSWERS[body.question],
          points,
          score: scores[0] + scores[1],
          finished: body.question === 1,
          scores,
        })
      }
      if (url.pathname === '/api/parties') return json([])
      if (url.pathname === '/api/quiz/leaderboard') return json(board)
      if (url.pathname === '/api/libraries/1/six-degrees' && input.method === 'POST') {
        started.push(await input.json())
        return json(DEGREES, 201)
      }
      if (url.pathname === '/api/libraries/1/six-degrees') return json({ have: 60, need: 50 })
      if (url.pathname === '/api/six-degrees/leaderboard') return json(degreesBoard)
      if (url.pathname.startsWith('/api/six-degrees/3/')) {
        const body = await input.json()
        steps.push({ url: url.pathname, body })
        const step = (out: Record<string, unknown>) => json({ direction: null, end: null, next: null, finished: false, score: 0, ...out })
        if (url.pathname.endsWith('/undo')) return step({ round: round(0, A, D, [A], [B, X], 0, 1) })
        if (url.pathname.endsWith('/give-up')) {
          degreesBoard = [
            {
              user_id: 1,
              username: 'me',
              thumb_url: null,
              you: true,
              points: 495,
              games: 1,
              reached: 1,
              rounds: 2,
              best_score: 495,
              last_score: 495,
              last_played_at: new Date().toISOString(),
            },
          ]
          return step({
            round: round(1, E, G, [E], [], 0),
            end: { outcome: 'gave_up', clicks: 0, shortest: 2, way: [E, F, G], rating: null, points: null },
            finished: true,
            score: 495,
          })
        }
        if (body.artist === X.key) return step({ round: round(0, A, D, [A, X], [A], 1), direction: 'further' })
        if (body.artist === B.key) return step({ round: round(0, A, D, [A, B], [D], 1, 1), direction: 'closer' })
        return step({
          round: round(0, A, D, [A, B, D], [], 2, 1),
          direction: 'closer',
          end: {
            outcome: 'reached',
            clicks: 2,
            shortest: 2,
            way: [A, B, D],
            rating: 'amazing',
            points: { clicks: 400, speed: 95, total: 495 },
          },
          next: round(1, E, G, [E], [F], 0),
          score: 495,
        })
      }
      if (url.pathname === '/api/game/stats')
        return json([{ mode: 'album', rounds: 12, correct: 9, points: 1234, best_streak: 5, streak: 0 }])
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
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
  const quizScores = await screen.findByRole('region', { name: 'The quiz’s scores' })
  expect(await within(quizScores).findByText('No scores yet.')).toBeTruthy()

  fireEvent.click(screen.getAllByRole('button', { name: 'Hard' })[0])
  fireEvent.click(screen.getByRole('button', { name: 'Start the quiz' }))
  await waitFor(() => expect(started).toEqual([{ level: 'hard', newer: NEWER }]))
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

it('waits for a question’s sound before its clock starts, and stops it once answered', async () => {
  let play: () => void = () => undefined
  const played = vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(function (this: HTMLMediaElement) {
    return this.src.endsWith('/sound.m4a') ? new Promise((go) => (play = go)) : Promise.resolve()
  })
  const paused = vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
  const { QuizGame } = await import('../components/QuizGame')
  const backwards = {
    kind: 'backwards',
    prompt: 'Which track is this, played backwards?',
    quote: null,
    picture: null,
    sound: true,
    choices: ['One', 'Two', 'Three', 'Four'].map((label) => ({ label })),
  }
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <QuizGame
          libraryId={1}
          quiz={{ ...QUIZ, questions: [backwards, QUIZ.questions[1]] } as never}
          onAgain={() => undefined}
          onClose={() => undefined}
        />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByText(/Turning it round/)).toBeTruthy()
  await waitFor(() =>
    expect(played.mock.contexts.some((el) => (el as HTMLMediaElement).src.endsWith('/api/quiz/7/questions/0/sound.m4a'))).toBe(true),
  )
  expect(screen.getByRole('button', { name: /Two/ })).toHaveProperty('disabled', true)
  play()
  await waitFor(() => expect(screen.getByRole('button', { name: /Two/ })).toHaveProperty('disabled', false))
  expect(screen.queryByText(/Turning it round/)).toBeNull()
  paused.mockClear()
  fireEvent.click(screen.getByRole('button', { name: /Two/ }))
  expect(await screen.findByText('Right: 190 points')).toBeTruthy()
  expect(paused).toHaveBeenCalled()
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
  await waitFor(() => expect(started).toEqual([{ level: 'adaptive', newer: NEWER }]))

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
  fireEvent.click(await screen.findByRole('switch', { name: 'Next question automatically' }))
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

it('plays a game of Six degrees at a level: colours by the way it goes, a backsy, and giving up', async () => {
  localStorage.setItem('six-degrees-music', 'off')
  HTMLMediaElement.prototype.play = vi.fn(() => Promise.resolve())
  HTMLMediaElement.prototype.pause = vi.fn()
  const { GamesPage } = await import('./GamesPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/games']}>
        <GamesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByText(/through the 60 artists with Sounds like artists/)).toBeTruthy()
  fireEvent.click(within(screen.getByRole('group', { name: 'Six degrees’ level' })).getByRole('button', { name: 'Hard' }))
  fireEvent.click(screen.getByRole('button', { name: 'Play Six degrees' }))
  await waitFor(() => expect(started).toEqual([{ level: 'hard' }]))
  expect(localStorage.getItem('six-degrees-level')).toContain('hard')

  // From one to the other, through who each sounds like.
  const game = await screen.findByRole('region', { name: 'Round 1 of 2' })
  expect(within(game).getByText('Alabama Shakes', { selector: 'span.truncate' })).toBeTruthy()
  expect(within(game).getByRole('heading', { name: 'Sounds like Alabama Shakes' })).toBeTruthy()

  // The wrong way: further away; then back, with the one backsy Hard has.
  fireEvent.click(within(game).getByRole('button', { name: 'Kyuss' }))
  expect(await within(game).findByText('Further away')).toBeTruthy()
  expect(steps[0]).toMatchObject({ url: '/api/six-degrees/3/moves', body: { round: 0, artist: 9 } })
  fireEvent.click(within(game).getByRole('button', { name: 'Go back (1 left)' }))
  await waitFor(() => expect(steps[1]).toMatchObject({ url: '/api/six-degrees/3/undo', body: { round: 0 } }))
  expect(await within(game).findByRole('heading', { name: 'Sounds like Alabama Shakes' })).toBeTruthy()
  expect(within(game).getByRole('button', { name: 'Go back (0 left)' })).toBeDisabled()

  // The right way: closer, and there in two clicks.
  fireEvent.click(within(game).getByRole('button', { name: 'Black Pumas' }))
  expect(await within(game).findByText('Closer')).toBeTruthy()
  fireEvent.click(within(game).getByRole('button', { name: 'Son Little' }))
  expect(await within(game).findByText('Amazing')).toBeTruthy()
  expect(within(game).getByText('2 steps: the shortest way there is')).toBeTruthy()
  expect(within(game).getByText('Points', { selector: 'dt' }).nextElementSibling?.textContent).toBe('495')

  // The next round: given up, and the shortest way shows.
  fireEvent.click(within(game).getByRole('button', { name: 'Next round' }))
  const second = await screen.findByRole('region', { name: 'Round 2 of 2' })
  fireEvent.click(within(second).getByRole('button', { name: 'Give up' }))
  expect(await within(second).findByText('Given up')).toBeTruthy()
  expect(within(second).getByText('The shortest way: 2 steps')).toBeTruthy()
  expect(within(second).getByRole('list', { name: 'Your way so far' }).textContent).toBe('Bruce Springsteen›Madonna›Lily Allen')

  fireEvent.click(within(second).getByRole('button', { name: 'Your score' }))
  const end = await screen.findByRole('region', { name: 'Your score' })
  expect(within(end).getByText('1 of 2 reached')).toBeTruthy()
  fireEvent.click(within(end).getByRole('button', { name: 'Back to Games' }))
  const scores = await screen.findByRole('region', { name: 'Six degrees’ scores' })
  await waitFor(() => expect(within(scores).getByText('50% of 2')).toBeTruthy())
})

it('puts the quiz on the TV window while it’s open, and plays it from here as the remote', async () => {
  const { serveTvWindow } = await import('../player/tv')
  const stop = serveTvWindow()
  // The TV window: it says hello, and hears what to show.
  const tv = new BroadcastChannel('humpback-tv')
  const shown: { game?: { game: string; number: number; question: { prompt: string }; choices: string[] } | null }[] = []
  tv.onmessage = (e) => e.data.type === 'state' && shown.push(e.data.state)
  tv.postMessage({ type: 'hello' })
  const { GamesPage } = await import('./GamesPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/games']}>
        <GamesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await waitFor(() => expect(screen.getAllByRole('button', { name: 'Show it in a TV window' })[0]).toHaveAttribute('aria-pressed', 'true'))
  fireEvent.click(await screen.findByRole('button', { name: 'Start the quiz' }))

  // Here, the remote: the choices only, no question or pictures.
  expect(await screen.findByText('The question is on the TV.')).toBeTruthy()
  expect(screen.queryByText('Who has been a member of Portishead?')).toBeNull()
  expect(document.querySelector('section img')).toBeNull()
  // There, the question, with no answer yet.
  const last = () => shown.at(-1)?.game
  await waitFor(() => expect(last()?.question.prompt).toBe('Who has been a member of Portishead?'))
  expect(last()).toMatchObject({ game: 'quiz', number: 1, choices: ['open', 'open', 'open', 'open'] })

  fireEvent.click(screen.getByRole('button', { name: /Liam Gallagher/ }))
  await waitFor(() => expect(last()?.choices).toEqual(['other', 'right', 'wrong', 'other']))
  expect(await screen.findByText('Not that one')).toBeTruthy()

  // Leaving the game takes it off the TV.
  cleanup()
  await waitFor(() => expect(shown.at(-1)?.game).toBeNull())
  stop()
  tv.close()
})

it('takes turns at the quiz: each player has their own question, Ready starts it, and the scores are theirs', async () => {
  const { GamesPage } = await import('./GamesPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/games']}>
        <GamesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.click(await screen.findByRole('button', { name: 'Take turns' }))
  fireEvent.change(screen.getByLabelText('Player 1'), { target: { value: 'Sam' } })
  // Not until each has a name of their own.
  fireEvent.change(screen.getByLabelText('Player 2'), { target: { value: 'sam' } })
  expect(screen.getByText('Each player needs a name of their own.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Start the quiz' })).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Player 2'), { target: { value: 'Alex' } })
  fireEvent.click(within(screen.getByRole('group', { name: 'Questions each' })).getByRole('button', { name: '3' }))
  fireEvent.click(screen.getByRole('button', { name: 'Start the quiz' }))
  await waitFor(() => expect(started).toEqual([{ level: 'medium', newer: NEWER, players: ['Sam', 'Alex'], each: 3 }]))
  expect(JSON.parse(localStorage.getItem('game-players')!)).toEqual({ on: true, names: ['Sam', 'Alex'] })

  // Sam first: the question waits for Ready.
  expect(await screen.findByRole('heading', { name: 'Sam' })).toBeTruthy()
  expect(screen.queryByText('Who has been a member of Portishead?')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Ready' }))
  fireEvent.click(await screen.findByRole('button', { name: /Beth Gibbons/ }))
  expect(await screen.findByText('Right: 190 points')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))

  // Then Alex, with the scores so far.
  expect(await screen.findByRole('heading', { name: 'Alex' })).toBeTruthy()
  expect(
    within(screen.getByRole('list', { name: 'The scores' }))
      .getAllByRole('listitem')
      .map((li) => li.textContent),
  ).toEqual(['🥇Sam190', 'Alex0'])
  fireEvent.click(screen.getByRole('button', { name: 'Ready' }))
  expect(await screen.findByText('Where are Radiohead from?')).toBeTruthy()
  expect(screen.getByText('Alex', { selector: 'span' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /Sweden/ }))
  expect(await screen.findByText('Not that one')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Your score' }))
  expect(await screen.findByText('Sam wins')).toBeTruthy()
})
