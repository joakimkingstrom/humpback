import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const titles = ['Airbag', 'Paranoid Android', 'Karma Police']
const item = (i: number) => ({
  item_id: 500 + i,
  item_key: 300 + i,
  title: titles[i],
  artist: 'Radiohead',
  album: 'OK Computer',
  year: 1997,
  album_item_key: 200,
  artist_item_key: 100,
  duration_ms: 200_000,
  thumb: null,
  codec: 'flac',
  container: 'flac',
  bitrate: 900,
  sampling_rate: 44100,
  bit_depth: 16,
  loudness: -9,
  gain: -3,
  peak: 1,
  start_ramp: [],
  end_ramp: [],
})
let cover: Record<string, unknown> | null = null
// Each track's album, when they aren't all OK Computer's.
let albums: number[] | null = null
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })

beforeEach(() => {
  cover = null
  albums = null
  vi.resetModules()
  localStorage.clear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      if (url.endsWith('/timeline')) return new Response(null, { status: 204 })
      if (url.endsWith('/lyrics'))
        return json({
          kind: 'synced',
          lines: [
            { time_ms: 0, text: 'In the next world war', words: [] },
            { time_ms: 4000, text: 'In a jackknifed juggernaut', words: [] },
          ],
        })
      if (url.includes('/library/albums/'))
        return json({
          item_key: 200,
          title: 'OK Computer',
          summary: 'The third album.',
          tracks: titles.map((t, i) => ({ item_key: 300 + i, title: t, original_title: null, duration_ms: 200_000 })),
        })
      if (url.includes('/library/artists/'))
        return json({ item_key: 100, title: 'Radiohead', country: null, summary: 'An English band.', similar: [] })
      if (url.includes('/auth/me')) return json({ preferences: {} })
      // (No libraries, so no other players to carry on from: see CarryOn.test.)
      if (url === '/api/libraries') return json([])
      return json({
        queue_id: 77,
        version: 1,
        selected_item_id: 500,
        total: 3,
        shuffled: false,
        items: titles.map((_, i) => ({ ...item(i), album_item_key: albums?.[i] ?? 200, cover_of: i === 0 ? cover : null })),
      })
    }),
  )
  HTMLMediaElement.prototype.play = vi.fn(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event('playing'))
    return Promise.resolve()
  })
  HTMLMediaElement.prototype.pause = vi.fn()
  HTMLMediaElement.prototype.canPlayType = vi.fn(() => 'probably') as never
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('opens full screen: the song, its track list, About and the lyrics; Esc closes', async () => {
  const { NowPlaying } = await import('./NowPlaying')
  const engine = await import('../player/engine')
  const view = await import('../player/nowPlaying')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlaying />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  expect(screen.queryByRole('dialog', { name: 'Now playing' })).not.toBeInTheDocument()
  act(() => view.openNowPlaying())
  const dialog = screen.getByRole('dialog', { name: 'Now playing' })
  expect(within(dialog).getByRole('heading', { name: 'Airbag' })).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'OK Computer' }).parentElement).toHaveTextContent('Radiohead · OK Computer (1997)')
  expect(within(dialog).getByText('Playing from OK Computer')).toBeInTheDocument()
  expect(await within(dialog).findByText('LYRICS')).toBeInTheDocument() // (line-synced)
  // The pills' borders say how good: line-synced lyrics are good (word by word is the best);
  // a FLAC played as it is is the best there is.
  expect(within(dialog).getByText('LYRICS')).toHaveAttribute('data-grade', 'good')
  expect(within(dialog).getByText('LYRICS')).toHaveClass('border-grade-good/50', 'bg-grade-good/15')
  expect(within(dialog).getByText('FLAC 16/44.1')).toHaveAttribute('data-grade', 'best')
  expect(within(dialog).getByText('FLAC 16/44.1')).toHaveClass('border-grade-best/50', 'bg-grade-best/15')

  // The cover turns over to the album's songs; one plays at a click.
  fireEvent.click(within(dialog).getByRole('button', { name: 'Show the track list' }))
  await act(async () => fireEvent.click(await within(dialog).findByRole('button', { name: /Karma Police/ })))
  expect(engine.getPlayerState().index).toBe(2)
  // (The ones before it are dimmed: played.)
  expect(
    within(dialog)
      .getByRole('button', { name: /Airbag/ })
      .closest('li'),
  ).toHaveClass('opacity-55')

  // About, and the lyrics.
  fireEvent.click(within(dialog).getByRole('button', { name: 'About, lyrics, and the queue' }))
  expect(await screen.findByText('An English band.')).toBeInTheDocument()
  expect(screen.getByText('The third album.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('tab', { name: 'Lyrics' }))
  expect(await screen.findByRole('button', { name: 'In a jackknifed juggernaut' })).toBeInTheDocument()
  // And the queue, beside the cover (not instead of it): no heading or pin there.
  fireEvent.click(screen.getByRole('tab', { name: 'Queue' }))
  const side = document.querySelector<HTMLElement>('aside[aria-label="About, lyrics, and the queue"]')!
  expect(within(side).getByText('Karma Police')).toBeInTheDocument()
  expect(within(side).queryByRole('button', { name: 'Pin the queue to the side' })).not.toBeInTheDocument()
  expect(within(side).queryByRole('button', { name: 'Unpin the queue' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('tab', { name: 'Lyrics' }))

  // Esc: the panel first, then the view.
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('tab', { name: 'Lyrics' })).not.toBeInTheDocument()
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog', { name: 'Now playing' })).not.toBeInTheDocument()
})

it('keeps the cover turned over as the next track plays, from another album too', async () => {
  albums = [200, 201, 200]
  const { NowPlaying } = await import('./NowPlaying')
  const engine = await import('../player/engine')
  const view = await import('../player/nowPlaying')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlaying />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'songs', item_keys: [300, 301, 302] }, 'Mix'))
  act(() => view.openNowPlaying())
  const dialog = screen.getByRole('dialog', { name: 'Now playing' })
  const turned = () => within(dialog).getByRole('button', { name: 'Show the track list' }).parentElement
  fireEvent.click(within(dialog).getByRole('button', { name: 'Show the track list' }))
  expect(turned()).toHaveClass('[transform:rotateY(180deg)]')
  await act(async () => engine.next())
  expect(await within(dialog).findByRole('heading', { name: 'Paranoid Android' })).toBeInTheDocument()
  expect(turned()).toHaveClass('[transform:rotateY(180deg)]')
})

it("keeps the corner's controls in one button until it's clicked", async () => {
  const { NowPlaying } = await import('./NowPlaying')
  const engine = await import('../player/engine')
  const view = await import('../player/nowPlaying')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlaying />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  act(() => view.openNowPlaying())
  const dialog = screen.getByRole('dialog', { name: 'Now playing' })
  // Tucked away: only the button they come out of, and the way out of the screen.
  expect(within(dialog).queryByRole('button', { name: 'Full screen' })).toBeNull()
  expect(within(dialog).queryByRole('button', { name: 'Mute' })).toBeNull()
  expect(within(dialog).getByRole('button', { name: 'Close now playing' })).toBeInTheDocument()
  const show = within(dialog).getByRole('button', { name: 'Show the controls' })
  expect(show).toHaveAttribute('aria-expanded', 'false')
  fireEvent.click(show)
  expect(within(dialog).getByRole('button', { name: 'Full screen' })).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'Mute' })).toBeInTheDocument()
  expect(within(dialog).getByRole('button', { name: 'The cover on the right' })).toBeInTheDocument()
  const hide = within(dialog).getByRole('button', { name: 'Hide the controls' })
  expect(hide).toHaveAttribute('aria-expanded', 'true')
  fireEvent.click(hide)
  expect(within(dialog).queryByRole('button', { name: 'Full screen' })).toBeNull()
})

it('About, as in the mockup: facts, members, the album with its stars, your plays and rating; and a swipe opens it', async () => {
  const base = vi.mocked(fetch).getMockImplementation()!
  vi.mocked(fetch).mockImplementation(async (input) => {
    const url = new URL((input as Request).url).pathname
    if (url.endsWith('/members'))
      return json({
        status: 'done',
        members: [
          {
            mbid: 'a',
            name: 'Thom Yorke',
            instruments: ['vocals', 'guitar'],
            begin: '1985',
            end: null,
            current: true,
            founder: true,
            item_key: null,
            bio: null,
            page_url: null,
            photo: null,
            photo_page: null,
          },
          {
            mbid: 'b',
            name: 'Jonny Greenwood',
            instruments: ['guitar'],
            begin: '1986',
            end: null,
            current: true,
            founder: false,
            item_key: null,
            bio: null,
            page_url: null,
            photo: null,
            photo_page: null,
          },
        ],
      })
    if (url.includes('/library/artists/'))
      return json({
        item_key: 100,
        title: 'Radiohead',
        country: 'GB',
        summary: 'An English band.',
        similar: [],
        art: null,
        thumb: null,
        tags: [{ id: 1, kind: 'genre', name: 'Alternative' }],
      })
    if (url.includes('/library/albums/'))
      return json({
        item_key: 200,
        title: 'OK Computer',
        year: 1997,
        summary: 'The third album.',
        critic_rating: 9,
        plays: 23,
        user_rating: 9,
        tracks: [],
      })
    return base(input)
  })
  const { NowPlaying } = await import('./NowPlaying')
  const engine = await import('../player/engine')
  const view = await import('../player/nowPlaying')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlaying />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  act(() => view.openNowPlaying())
  const dialog = screen.getByRole('dialog', { name: 'Now playing' })
  // A swipe in from the right edge opens it.
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1400 })
  fireEvent.pointerDown(dialog, { button: 0, clientX: 1390, clientY: 300 })
  fireEvent.pointerUp(dialog, { clientX: 1250, clientY: 305 })
  const panel = document.querySelector<HTMLElement>('aside[aria-label="About, lyrics, and the queue"]')!
  expect(panel).not.toHaveAttribute('aria-hidden', 'true')
  expect(await within(panel).findByText('Thom Yorke')).toBeTruthy()
  expect(within(panel).getByText('1985')).toBeTruthy() // formed
  expect(within(panel).getByText('United Kingdom')).toBeTruthy()
  expect(within(panel).getByText('Alternative')).toBeTruthy()
  expect(within(panel).getByText(/played 23 times here · your rating/)).toBeTruthy()
  expect(within(panel).getAllByRole('img', { name: '4.5 out of 5 stars' }).length).toBe(2) // (the critics', yours)
  // A swipe right on it closes it.
  fireEvent.pointerDown(dialog, { button: 0, clientX: 1200, clientY: 300 })
  fireEvent.pointerUp(dialog, { clientX: 1320, clientY: 302 })
  expect(document.querySelector('aside[aria-label="About, lyrics, and the queue"]')).toHaveAttribute('aria-hidden', 'true')
})

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>
}

it('a cover: its pill goes to the original in your library, and an info icon to SecondHandSongs', async () => {
  cover = {
    artist: 'Portishead',
    title: 'Glory Box',
    url: 'https://secondhandsongs.com/work/1',
    cover_url: null,
    source: 'secondhandsongs',
    artist_item_key: 101,
    original_item_key: 304,
    original_album_item_key: 202,
    original_versions: 1,
  }
  const { NowPlaying } = await import('./NowPlaying')
  const engine = await import('../player/engine')
  const view = await import('../player/nowPlaying')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlaying />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  act(() => view.openNowPlaying())
  const dialog = screen.getByRole('dialog', { name: 'Now playing' })
  expect(within(dialog).getByRole('link', { name: 'The original on SecondHandSongs' })).toHaveAttribute(
    'href',
    'https://secondhandsongs.com/work/1',
  )
  fireEvent.click(within(dialog).getByRole('button', { name: /A cover · the original by Portishead/ }))
  expect(screen.getByTestId('where')).toHaveTextContent('/library/albums/202')
  expect(screen.queryByRole('dialog', { name: 'Now playing' })).not.toBeInTheDocument()
})
