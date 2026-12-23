import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { TvDegrees, TvQuiz } from './tvGame'

// A Chromecast that shows games, without Google's library: what the computer tells it.
const told: unknown[] = []
vi.mock('./cast', () => ({ castsGames: () => true, tellReceiver: (m: unknown) => told.push(m) }))
const { castGame, picturesOf, playGameSample, stopGameSample } = await import('./castGame')

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let signedAsk: string[][] = []

beforeEach(() => {
  told.length = 0
  signedAsk = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/libraries/5/cast/pictures') {
        const { paths } = (await input.json()) as { paths: string[] }
        signedAsk.push(paths)
        return json({ urls: paths.map((p) => (p.startsWith('/library/') ? `https://music.example.com/api/cast/p/${p.length}` : null)) })
      }
      if (url.pathname === '/api/libraries/5/rate/sample')
        return json({ playable: true, reason: null, preview: { item_key: 300, url: '/x', start_ms: 1800, quiet_intro: false } })
      if (url.pathname === '/api/libraries/5/cast/clip') return json({ url: 'https://music.example.com/api/cast/k/t', start_ms: 1800 })
      return new Response('{}', { status: 404 })
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

const artist = (key: number, thumb: string | null) => ({ key, title: `A${key}`, thumb })
const degrees: TvDegrees = {
  game: 'six-degrees',
  libraryId: 5,
  number: 1,
  of: 5,
  score: 0,
  round: {
    number: 0,
    start: artist(1, '/library/metadata/1/thumb/1'),
    goal: artist(2, '/library/metadata/2/thumb/1'),
    path: [artist(1, '/library/metadata/1/thumb/1')],
    choices: [artist(3, null), artist(4, '/own/' + 'a'.repeat(40))],
    clicks: 0,
    undos: 0,
  },
  direction: null,
  end: null,
  clock: null,
  over: null,
  party: null,
}

it('sends the game with a signed link for each of its pictures, signed once', async () => {
  expect(picturesOf(degrees)).toEqual(['/library/metadata/1/thumb/1', '/library/metadata/2/thumb/1', '/own/' + 'a'.repeat(40)])
  await castGame(degrees)
  expect(told).toEqual([
    {
      type: 'game',
      view: degrees,
      pictures: {
        '/library/metadata/1/thumb/1': 'https://music.example.com/api/cast/p/27',
        '/library/metadata/2/thumb/1': 'https://music.example.com/api/cast/p/27',
      },
      sentAt: expect.any(Number),
    },
  ])
  // The same view again: nothing new. The next: its pictures are signed already.
  await castGame(degrees)
  await castGame({ ...degrees, number: 2 })
  expect(told).toHaveLength(2)
  expect(signedAsk).toHaveLength(1)
  // The game's over: the TV goes back, and its music stops.
  await castGame(null)
  expect(told.slice(2)).toEqual([
    { type: 'game', view: null, pictures: {}, sentAt: expect.any(Number) },
    { type: 'clip', url: null },
  ])
})

it('asks for the quiz’s cover and its choices’ pictures, not its photos (web addresses already)', () => {
  const quiz = {
    game: 'quiz',
    question: {
      picture: '/library/metadata/9/thumb/1',
      choices: [
        { label: 'Beth', photo: 'https://upload.example.org/beth.jpg' },
        { label: 'X', picture: '/library/metadata/8/thumb/1' },
      ],
    },
  } as unknown as TvQuiz
  expect(picturesOf(quiz)).toEqual(['/library/metadata/9/thumb/1', '/library/metadata/8/thumb/1'])
})

it('plays a game’s music on the Chromecast, from where the music starts', async () => {
  await playGameSample(5, 'artist', 100)
  expect(told).toEqual([{ type: 'clip', url: 'https://music.example.com/api/cast/k/t', start: 1.8 }])
  stopGameSample()
  expect(told.at(-1)).toEqual({ type: 'clip', url: null })
})
