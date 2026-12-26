import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import type { TvGame, TvIntro } from '../player/tvGame'
import { IntroGamePage, RatePage } from './RatePage'

// The TV window: open or not, and what the game shows on it.
const tv = vi.hoisted(() => ({ open: false, shown: [] as (TvGame | null)[] }))
vi.mock('../player/tv', async (actual) => ({
  ...(await actual<typeof import('../player/tv')>()),
  useTvWindowOpen: () => tv.open,
  setTvGame: (view: TvGame | null) => tv.shown.push(view),
}))

/** jsdom can't play audio: a stand-in that "loads" and "plays" at once. */
class FakeAudio extends EventTarget {
  src = ''
  preload = ''
  currentTime = 0
  paused = true
  play() {
    this.paused = false
    return Promise.resolve()
  }
  pause() {
    this.paused = true
    this.dispatchEvent(new Event('pause'))
  }
}

const song = (key: number, title: string) => ({
  item_key: key,
  kind: 'track',
  title,
  subtitle: 'Radiohead',
  album_title: 'OK Computer',
  album_item_key: 200,
  thumb: null,
  year: 1997,
  duration_ms: 240_000,
  popularity: 1000,
  summary: null,
  critic_rating: null,
  user_rating: null,
  plays: 3,
})
const preview = (key: number) => ({ item_key: key, url: `/clip/${key}.m4a`, start_ms: 1700, quiet_intro: false })
const radiohead = { item_key: 100, kind: 'artist', title: 'Radiohead', subtitle: null, thumb: null }
const trackHit = (key: number, title: string) => ({ item_key: key, kind: 'track', title, subtitle: 'Radiohead', thumb: null })

let game: Record<string, unknown> = {}
let fetchMock: ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>

beforeAll(() => {
  vi.stubGlobal('Audio', FakeAudio)
})

beforeEach(() => {
  game = {}
  tv.open = false
  tv.shown = []
  localStorage.setItem('humpback.intro', JSON.stringify({ kind: 'track' }))
  localStorage.setItem('humpback.rate.swiped', '1')
  fetchMock = vi.fn<(input: Request) => Promise<Response>>(async (input: Request) => {
    const url = new URL(input.url)
    const path = url.pathname
    const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
    if (path === '/api/auth/me')
      return json({
        id: 1,
        username: 'joakim',
        email: null,
        thumb_url: null,
        is_admin: false,
        preferences: {
          accent: null,
          skip_threshold: 80,
          phone_start: 'rate',
          game: { round_seconds: 30, max_guesses: 3, artist_feedback: true, playlist: 'Guess the intro', popularity: 'mixed', ...game },
        },
      })
    if (path === '/api/libraries')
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
    if (path === '/api/libraries/1/sync')
      return json({
        active: null,
        last: null,
        last_sync_at: null,
        counts: { artists: 1, albums: 1, tracks: 2, rated_tracks: 0, plays: 0 },
      })
    if (path === '/api/libraries/1/rate/queue') return json([song(1, 'Airbag'), song(2, 'Paranoid Android')])
    if (path === '/api/libraries/1/library/tags') return json([])
    if (path === '/api/libraries/1/game/round') {
      const key = Number(url.searchParams.get('item_key'))
      return json({ playable: true, reason: null, preview: preview(key) })
    }
    if (path === '/api/libraries/1/game/search') {
      const kind = url.searchParams.get('kind')
      if (kind === 'artist') return json([radiohead])
      if (url.searchParams.get('artist') === '100') return json([trackHit(1, 'Airbag'), trackHit(3, 'Lucky')])
      return json([])
    }
    if (path === '/api/libraries/1/game/check') {
      // The answer is Airbag (1) by Radiohead (100); Lucky (3) is Radiohead too.
      const body = await input.clone().json()
      if (body.guess_kind === 'artist') return json({ correct: false, artist_correct: body.guess === 100 })
      return json({ correct: body.guess === body.target, artist_correct: [1, 3].includes(body.guess) })
    }
    if (path === '/api/libraries/1/rate/sample') {
      const key = Number(url.searchParams.get('item_key'))
      return json({ playable: true, reason: null, preview: preview(key * 10) })
    }
    if (path === '/api/game/stats') return json([])
    if (path === '/api/game/results') {
      const body = await input.clone().json()
      return json({ mode: body.mode, rounds: 1, correct: 1, points: body.points, best_streak: body.streak })
    }
    return json({ detail: 'Not found' })
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.unstubAllGlobals()
  vi.stubGlobal('Audio', FakeAudio)
})

async function posted(path: string) {
  const calls = fetchMock.mock.calls.filter(([r]) => new URL(r.url).pathname === path && r.method === 'POST')
  return Promise.all(calls.map(([r]) => r.clone().json()))
}

describe('Guess the intro', () => {
  it('hides the card, takes guesses (wrong ones cost time) and reveals it on the right one', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <IntroGamePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    // On a phone: how it works first, and a Start tap (which lets iPhones play the music).
    const intro = await screen.findByRole('region', { name: '♪ Guess the intro' })
    expect(intro).toHaveTextContent('Name the track before the time runs out.')
    expect(intro).toHaveTextContent('30 seconds, 3 guesses.')
    expect(intro).toHaveTextContent('the artist shows after 18 seconds')
    fireEvent.click(screen.getByRole('button', { name: '▶ Start' }))
    // The song plays with the card hidden; no stars until it's answered.
    expect(await screen.findByRole('heading', { name: '? ? ?' })).toBeInTheDocument()
    expect(screen.queryByRole('slider', { name: 'Rate Airbag' })).not.toBeInTheDocument()
    await screen.findByText(/^\d+ s$/)

    // Pick the artist, then one of their songs.
    const box = screen.getByRole('searchbox', { name: 'Your guess' })
    fireEvent.change(box, { target: { value: 'rad' } })
    fireEvent.click(await screen.findByRole('button', { name: /Radiohead/ }))
    expect(await screen.findByText('Right artist! +3')).toBeInTheDocument()
    expect(screen.getByText('3 guesses left')).toBeInTheDocument()
    fireEvent.click(await screen.findByRole('button', { name: /Lucky/ }))
    expect(await screen.findByText('Right artist, but not “Lucky”: −3 s')).toBeInTheDocument()
    expect(screen.getByText('2 guesses left')).toBeInTheDocument()
    fireEvent.click(await screen.findByRole('button', { name: /Airbag/ }))

    expect(await screen.findByText(/Correct! \+\d+/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Airbag' })).toBeInTheDocument()
    expect(screen.getByRole('slider', { name: 'Rate Airbag' })).toBeInTheDocument()
    await vi.waitFor(async () => {
      const [result] = await posted('/api/game/results')
      expect(result).toMatchObject({ mode: 'track', correct: true, streak: 1 })
      expect(result.points).toBeGreaterThan(20) // the seconds left, plus 3 for the artist
    })
    // The next card's song was prepared while this one played.
    const rounds = fetchMock.mock.calls.map(([r]) => new URL(r.url)).filter((u) => u.pathname === '/api/libraries/1/game/round')
    expect(rounds.map((u) => u.searchParams.get('item_key'))).toEqual(expect.arrayContaining(['1', '2']))

    // Next card: a new round.
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    })
    expect(await screen.findByRole('heading', { name: '? ? ?' })).toBeInTheDocument()
  })
})

describe('Guess the intro on a TV', () => {
  it('shows the card on the TV, the answer only once it’s guessed, and is the remote here', async () => {
    tv.open = true
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <IntroGamePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: '▶ Start' }))
    expect(await screen.findByText('The card is on the TV.')).toBeInTheDocument()
    const last = () => tv.shown.at(-1) as TvIntro
    await vi.waitFor(() => expect(last()).toMatchObject({ game: 'intro', mode: 'track', phase: 'playing', title: null, details: null }))
    expect(last().clock?.seconds).toBe(30)

    const box = screen.getByRole('searchbox', { name: 'Your guess' })
    fireEvent.change(box, { target: { value: 'rad' } })
    fireEvent.click(await screen.findByRole('button', { name: /Radiohead/ }))
    await vi.waitFor(() => expect(last().feedback).toEqual({ tone: 'good', text: 'Right artist! +3' }))
    expect(last().title).toBeNull()
    fireEvent.click(await screen.findByRole('button', { name: /Airbag/ }))

    await vi.waitFor(() =>
      expect(last()).toMatchObject({ phase: 'won', title: 'Airbag', details: 'Radiohead · OK Computer · 1997', clock: null }),
    )
    expect(last().result).toMatch(/^Correct! \+\d+$/)
    expect(last().score).toBeGreaterThan(20)
  })
})

describe('Guess the intro on an iPhone', () => {
  it("asks for a tap when the phone won't play without one, instead of failing", async () => {
    let refuse = true
    // (The app keeps one audio element: refuse its first song, as an iPhone would after a slow load.)
    const play = FakeAudio.prototype.play
    const spy = vi.spyOn(FakeAudio.prototype, 'play').mockImplementation(function (this: FakeAudio) {
      if (refuse && this.src.includes('/clip/')) {
        refuse = false
        return Promise.reject(Object.assign(new Error('Not allowed'), { name: 'NotAllowedError' }))
      }
      return play.call(this)
    })
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <IntroGamePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: '▶ Start' }))
    const tap = await screen.findByRole('button', { name: '▶ Tap to play the track' })
    expect(screen.queryByText(/Something went wrong/)).not.toBeInTheDocument()
    fireEvent.click(tap)
    await screen.findByText(/^\d+ s$/) // the clock runs: the song plays
    expect(screen.queryByRole('button', { name: '▶ Tap to play the track' })).not.toBeInTheDocument()
    spy.mockRestore()
  })
})

describe('Guess the intro settings', () => {
  it('ends the round when the guesses run out, and says nothing about the artist when asked not to', async () => {
    game = { max_guesses: 1, artist_feedback: false }
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <IntroGamePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: '▶ Start' }))
    expect(await screen.findByRole('heading', { name: '? ? ?' })).toBeInTheDocument()
    expect(await screen.findByText('1 guess left')).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Your guess' }), { target: { value: 'rad' } })
    fireEvent.click(await screen.findByRole('button', { name: /Radiohead/ }))
    // No feedback on the artist: it just narrows the search.
    fireEvent.click(await screen.findByRole('button', { name: /Lucky/ }))
    expect(await screen.findByText(/Out of guesses · \+3 for the artist/)).toBeInTheDocument()
    expect(screen.queryByText(/Right artist/)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Airbag' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Top 5 tracks by Radiohead to “Guess the intro”/ })).toBeInTheDocument()
  })
})

describe('Play tracks (while rating)', () => {
  it("plays each card's track as it comes up and prepares the next one", async () => {
    localStorage.setItem('humpback.rate', JSON.stringify({ layout: 'swipe', autoplay: true, kind: 'album' }))
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <RatePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    // The card is shown as usual (no game), with its song playing.
    expect(await screen.findByRole('heading', { name: 'Airbag' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Stop Airbag' })).toBeInTheDocument()
    const samples = () =>
      fetchMock.mock.calls
        .map(([r]) => new URL(r.url))
        .filter((u) => u.pathname === '/api/libraries/1/rate/sample')
        .map((u) => `${u.searchParams.get('mode')}:${u.searchParams.get('item_key')}`)
    expect(samples()).toEqual(expect.arrayContaining(['album:1', 'album:2']))
    expect(screen.getByRole('button', { name: '▶ Play tracks' })).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('Playing tracks from a card', () => {
  it('keeps playing the next cards until stopped', async () => {
    localStorage.setItem('humpback.rate', JSON.stringify({ layout: 'swipe', kind: 'track' }))
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <RatePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const samples = () =>
      fetchMock.mock.calls
        .map(([r]) => new URL(r.url))
        .filter((u) => u.pathname === '/api/libraries/1/rate/sample')
        .map((u) => u.searchParams.get('item_key'))
    fireEvent.click(await screen.findByRole('button', { name: 'Play a preview of Airbag' }))
    expect(await screen.findByRole('button', { name: 'Stop Airbag' })).toBeInTheDocument()
    // The next card plays too, without another tap.
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Skip' }))
    })
    expect(await screen.findByRole('button', { name: 'Stop Paranoid Android' })).toBeInTheDocument()
    expect(samples()).toEqual(expect.arrayContaining(['1', '2']))
    // Stop: it stays stopped.
    fireEvent.click(screen.getByRole('button', { name: 'Stop Paranoid Android' }))
    expect(await screen.findByRole('button', { name: 'Play a preview of Paranoid Android' })).toBeInTheDocument()
    expect(JSON.parse(localStorage.getItem('humpback.rate')!).autoplay).toBe(false)
  })
})

describe('The guess box', () => {
  it("searches the artist's tracks once the round shows the artist, without covers", async () => {
    const { GuessBox } = await import('../components/IntroGame')
    const props = {
      libraryId: 1,
      mode: 'track' as const,
      targetTitle: 'Airbag',
      feedback: null,
      guessesLeft: 3,
      artistFeedback: true,
      onGuess: async () => ({ correct: false, artistCorrect: null }),
      onGiveUp: () => {},
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const { rerender, container } = render(
      <QueryClientProvider client={client}>
        <GuessBox {...props} revealedArtist={null} />
      </QueryClientProvider>,
    )
    expect(screen.getByRole('searchbox', { name: 'Your guess' })).toHaveAttribute('placeholder', 'Artist or track…')
    rerender(
      <QueryClientProvider client={client}>
        <GuessBox {...props} revealedArtist={{ item_key: 100, kind: 'artist', title: 'Radiohead', subtitle: null, thumb: null }} />
      </QueryClientProvider>,
    )
    const box = screen.getByRole('searchbox', { name: 'Your guess' })
    expect(box).toHaveAttribute('placeholder', 'A track by Radiohead…')
    fireEvent.focus(box)
    expect(await screen.findByRole('button', { name: /Lucky/ })).toBeInTheDocument()
    expect(container.querySelector('img')).toBeNull() // no covers to give it away
    // Cleared: every song again (it isn't put back).
    fireEvent.click(screen.getByRole('button', { name: 'Clear Radiohead' }))
    expect(box).toHaveAttribute('placeholder', 'Artist or track…')
  })
})
