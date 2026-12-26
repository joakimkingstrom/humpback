import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { TvState } from '../player/tv'
import { TvPage } from './TvPage'

const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { 'content-type': 'application/json' } })
beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => json({ albums: [] })),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const item = {
  item_id: 1,
  item_key: 300,
  title: 'Monday Evening',
  artist: 'Satin Tube',
  album: 'Grate Slowly and See',
  thumb: null,
  artist_item_key: 100,
  album_item_key: 200,
}
const lines = [{ t: 0, e: 4, text: 'Took the long way round', words: [] }]

it('shows what the player plays, then karaoke, as the player tells it', async () => {
  const player = new BroadcastChannel('humpback-tv')
  const hellos: string[] = []
  const asked: unknown[] = []
  player.onmessage = (e) => {
    hellos.push(e.data.type)
    if (e.data.type === 'karaoke') asked.push(e.data.mode)
  }
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TvPage />
    </QueryClientProvider>,
  )
  expect(screen.getByText(/Waiting for the player/)).toBeTruthy()
  await vi.waitFor(() => expect(hellos).toContain('hello'))

  const say = (over: Partial<TvState>) =>
    act(() =>
      player.postMessage({
        type: 'state',
        state: { libraryId: 5, item, position: 1, duration: 200, playing: true, sentAt: Date.now(), karaoke: null, ...over },
      }),
    )
  say({})
  expect(await screen.findByText('Monday Evening')).toBeTruthy()
  expect(screen.getByText('Satin Tube · Grate Slowly and See')).toBeTruthy()
  say({ karaoke: { mode: 'karaoke', lines, byWord: false, nudge: 0, size: 1 } })
  expect(await screen.findByText('Took the long way round')).toBeTruthy()
  // Its own switch: it asks the player's window for sing-along, or what's playing.
  expect(screen.getByRole('radio', { name: 'Karaoke' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(screen.getByRole('radio', { name: 'Sing-along' }))
  fireEvent.click(screen.getByRole('radio', { name: 'Now playing' }))
  await vi.waitFor(() => expect(asked).toEqual(['sing', null]))
  player.close()
})

const artist = (key: number, title: string) => ({ key, title, thumb: null })

it('shows a game instead of what’s playing while one is on, without the switch', async () => {
  const player = new BroadcastChannel('humpback-tv')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TvPage />
    </QueryClientProvider>,
  )
  const say = (game: TvState['game']) =>
    act(() =>
      player.postMessage({
        type: 'state',
        state: { libraryId: 5, item, position: 1, duration: 200, playing: true, sentAt: Date.now(), karaoke: null, game },
      }),
    )
  say({
    game: 'quiz',
    libraryId: 5,
    number: 3,
    of: 10,
    level: 'Medium',
    score: 380,
    question: {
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
    } as never,
    choices: ['other', 'right', 'wrong', 'other'],
    verdict: { text: 'Not that one', tone: 'danger' },
    clock: null,
    over: null,
    party: null,
  })
  expect(await screen.findByText('Where are Radiohead from?')).toBeTruthy()
  expect(screen.getByText('Question 3 of 10', { exact: false })).toBeTruthy()
  expect(screen.getByText('Not that one')).toBeTruthy()
  expect(screen.getByText('United Kingdom').closest('[data-state]')).toHaveAttribute('data-state', 'right')
  expect(screen.queryByRole('radio', { name: 'Karaoke' })).toBeNull()

  const [a, b, c] = [artist(1, 'Alabama Shakes'), artist(2, 'Black Pumas'), artist(4, 'Son Little')]
  say({
    game: 'six-degrees',
    libraryId: 5,
    number: 1,
    of: 5,
    score: 0,
    round: { number: 0, start: a, goal: c, path: [a, b], choices: [c], clicks: 1, undos: 0 },
    direction: 'closer',
    end: null,
    clock: { startedAt: Date.now(), seconds: 30 },
    over: null,
    party: null,
  })
  expect(await screen.findByText('Closer')).toBeTruthy()
  expect(screen.getByRole('timer')).toBeTruthy()
  say({
    game: 'six-degrees',
    libraryId: 5,
    number: 5,
    of: 5,
    score: 1490,
    round: { number: 4, start: a, goal: c, path: [a, b, c], choices: [], clicks: 2, undos: 0 },
    direction: 'closer',
    end: null,
    clock: null,
    over: { score: 1490, reached: [true, true, false, true, true] },
    party: null,
  })
  expect(await screen.findByText('4 of 5 reached')).toBeTruthy()

  // Taking turns: whose turn it is, then who won.
  const party = { players: ['Sam', 'Alex'], scores: [300, 120], turn: 'Alex', ready: false }
  const round = { number: 1, start: a, goal: c, path: [a], choices: [b], clicks: 0, undos: 0 }
  const turn = { game: 'six-degrees', libraryId: 5, number: 2, of: 4, score: 420, round, direction: null, end: null, clock: null } as const
  say({ ...turn, over: null, party })
  expect(await screen.findByRole('heading', { name: 'Alex' })).toBeTruthy()
  expect(screen.getByText('Next up')).toBeTruthy()
  expect(
    within(screen.getByRole('list', { name: 'The scores' }))
      .getAllByRole('listitem')
      .map((li) => li.textContent),
  ).toEqual(['🥇Sam300', '🥈Alex120'])
  say({ ...turn, over: null, party: { ...party, ready: true } })
  expect(await screen.findByText('Alex', { selector: 'b' })).toBeTruthy()
  expect(screen.queryByText('Next up')).toBeNull()
  say({ ...turn, over: { score: 420, reached: [true, false, false, false] }, party })
  expect(await screen.findByRole('heading', { name: 'Sam wins' })).toBeTruthy()

  // The game over: back to what's playing.
  say(null)
  expect(await screen.findByText('Monday Evening')).toBeTruthy()
  player.close()
})

it('shows Guess the intro’s card, and the answer only once the round’s over', async () => {
  const player = new BroadcastChannel('humpback-tv')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TvPage />
    </QueryClientProvider>,
  )
  const card = {
    game: 'intro',
    libraryId: 5,
    mode: 'track',
    score: 40,
    streak: 2,
    thumb: null,
    phase: 'playing',
    clock: { startedAt: Date.now(), seconds: 30 },
    details: null,
    song: null,
    title: null,
    feedback: { tone: 'bad', text: 'Not “Lucky”: −3 s' },
    result: null,
  } as const
  const say = (game: TvState['game']) =>
    act(() =>
      player.postMessage({
        type: 'state',
        state: { libraryId: 5, item, position: 1, duration: 200, playing: true, sentAt: Date.now(), karaoke: null, game },
      }),
    )
  say(card)
  expect(await screen.findByRole('heading', { name: 'Which track is it?' })).toBeTruthy()
  expect(screen.getByText('Streak 2', { exact: false })).toBeTruthy()
  expect(screen.getByText('Not “Lucky”: −3 s')).toBeTruthy()
  expect(screen.getByRole('timer')).toBeTruthy()
  expect(screen.queryByText('Radiohead · OK Computer · 1997')).toBeNull()

  say({ ...card, details: 'Radiohead · OK Computer · 1997' })
  expect(await screen.findByText('Radiohead · OK Computer · 1997')).toBeTruthy()

  say({
    ...card,
    phase: 'won',
    clock: null,
    details: 'Radiohead · OK Computer · 1997',
    title: 'Airbag',
    feedback: null,
    result: 'Correct! +22',
  })
  expect(await screen.findByRole('heading', { name: 'Airbag' })).toBeTruthy()
  expect(screen.getByRole('status')).toHaveTextContent('Correct! +22')
  expect(screen.queryByRole('timer')).toBeNull()
  player.close()
})
