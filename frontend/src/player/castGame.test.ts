import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { TvDegrees, TvIntro, TvQuiz } from './tvGame'

// A Chromecast that shows games, without Google's library: what the computer tells it, and
// what it says back.
const told: unknown[] = []
type Said = { type?: string; playing?: string }
const hearing: { match: (m: Said) => boolean; ms: number; heard: (said: boolean) => void }[] = []
vi.mock('./cast', () => ({
  castsGames: () => true,
  tellReceiver: (m: unknown) => told.push(m),
  hearFromReceiver: (match: (m: Said) => boolean, ms: number) => new Promise((heard) => hearing.push({ match, ms, heard })),
}))
const { castGame, picturesOf, playGameSample, playRoundClip, ROUND_WAIT_MS, stopGameSample } = await import('./castGame')

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let signedAsk: string[][] = []

beforeEach(() => {
  told.length = 0
  hearing.length = 0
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

it('asks for Guess the intro’s card picture', () => {
  const card = { game: 'intro', thumb: '/library/metadata/7/thumb/1' } as unknown as TvIntro
  expect(picturesOf(card)).toEqual(['/library/metadata/7/thumb/1'])
})

it('starts a round’s clock once the Chromecast says the music has', async () => {
  let started = false
  const round = playRoundClip(5, 'game:5:track:1', { item_key: 300, url: '/x', start_ms: 1800, quiet_intro: false }).then(() => {
    started = true
  })
  await vi.waitFor(() => expect(hearing).toHaveLength(1))
  const sent = told.at(-1) as { type: string; url: string; start: number; id: string }
  expect(sent).toMatchObject({ type: 'clip', url: 'https://music.example.com/api/cast/k/t', start: 1.8 })
  expect(hearing[0].ms).toBe(ROUND_WAIT_MS)
  expect(hearing[0].match({ type: 'clip', playing: 'another' })).toBe(false)
  expect(started).toBe(false)
  expect(hearing[0].match({ type: 'clip', playing: sent.id })).toBe(true)
  hearing[0].heard(true)
  await round
  expect(started).toBe(true)
})
