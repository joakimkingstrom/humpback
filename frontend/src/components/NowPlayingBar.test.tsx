import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { formatLabel } from '../player/format'

const item = {
  item_id: 500,
  item_key: 300,
  title: 'Paranoid Android',
  artist: 'Radiohead',
  album: 'OK Computer',
  year: 1997,
  album_item_key: 200,
  artist_item_key: 100,
  duration_ms: 383_000,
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
  added_by: 'you' as const,
  requested: false,
}

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) =>
      input.url.endsWith('/timeline')
        ? new Response(null, { status: 204 })
        : // (No libraries, so no other players to carry on from: see CarryOn.test.)
          new URL(input.url).pathname === '/api/libraries'
          ? new Response('[]', { headers: { 'content-type': 'application/json' } })
          : new Response(
              JSON.stringify({
                queue_id: 77,
                version: 1,
                selected_item_id: 500,
                total: 3,
                shuffled: false,
                items: [item, { ...item, item_id: 501, item_key: 301, title: 'Karma Police' }],
              }),
              { headers: { 'content-type': 'application/json' } },
            ),
    ),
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

it('names the file as Plex has it', () => {
  expect(formatLabel(item)).toBe('FLAC 16/44.1')
  expect(formatLabel({ ...item, sampling_rate: 96000, bit_depth: 24 })).toBe('FLAC 24/96')
  expect(formatLabel({ ...item, codec: 'mp3', bitrate: 320, bit_depth: null })).toBe('MP3 320')
  expect(formatLabel({ ...item, codec: null })).toBeNull()
})

it('stays in Play with nothing playing, with Play on there to reach your other players', async () => {
  const { NowPlayingBar } = await import('./NowPlayingBar')
  const bar = (path: string) => (
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <NowPlayingBar />
      </MemoryRouter>
    </QueryClientProvider>
  )
  const { unmount } = render(bar('/play'))
  expect(screen.getByLabelText('Nothing playing')).toHaveTextContent('Nothing playing')
  expect(screen.getByRole('button', { name: 'Playing on' })).toBeInTheDocument()
  expect(document.documentElement.style.getPropertyValue('--np-bottom')).toBe('76px')
  // The mini player, as chosen, stays with nothing playing: Play on and back to the bar in it.
  fireEvent.click(screen.getByRole('button', { name: 'Mini player' }))
  expect(localStorage.getItem('humpback-mini-player')).toBe('1')
  expect(screen.getByLabelText('Nothing playing')).toHaveStyle({ width: '104px', height: '104px' })
  expect(screen.getByRole('button', { name: 'Playing on' })).toBeInTheDocument()
  expect(document.documentElement.style.getPropertyValue('--np-bottom')).toBe('0px')
  fireEvent.click(screen.getByRole('button', { name: 'Back to the bar' }))
  expect(localStorage.getItem('humpback-mini-player')).toBe('0')
  expect(screen.getByRole('button', { name: 'Mini player' })).toBeInTheDocument()
  unmount()
  // (Elsewhere, nothing until something plays.)
  render(bar('/library/artists'))
  expect(screen.queryByLabelText('Nothing playing')).not.toBeInTheDocument()
  expect(document.documentElement.style.getPropertyValue('--np-bottom')).toBe('0px')
})

it('shows nothing until something plays, then the track, its controls and the queue', async () => {
  const { NowPlayingBar } = await import('./NowPlayingBar')
  const engine = await import('../player/engine')
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlayingBar />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(container).toBeEmptyDOMElement()

  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  expect(screen.getByLabelText('Now playing')).toBeInTheDocument()
  expect(screen.getByText('Paranoid Android')).toBeInTheDocument()
  // The artist and the album, each a link to its page; the track's stars.
  expect(screen.getByRole('link', { name: 'Radiohead' })).toHaveAttribute('href', expect.stringMatching(/^\/library\/artists\//))
  expect(screen.getByRole('link', { name: 'OK Computer' })).toHaveAttribute('href', expect.stringMatching(/^\/library\/albums\//))
  // The album's year after it (not a part of the link).
  // The artist, and under it the album and its year.
  expect(screen.getByRole('link', { name: 'OK Computer' }).parentElement).toHaveTextContent(/^OK Computer \(1997\)$/)
  expect(screen.getByRole('link', { name: 'Radiohead' }).parentElement).toHaveTextContent(/^Radiohead$/)
  expect(screen.getAllByRole('slider', { name: /^Rate / }).length).toBeGreaterThan(0)
  expect(screen.getByText('FLAC 16/44.1')).toBeInTheDocument()
  for (const name of ['Shuffle', 'Previous', 'Pause', 'Next', 'Repeat', 'Stop and close the player', 'Queue', 'Mute', 'Volume']) {
    expect(screen.getByLabelText(name)).toBeInTheDocument()
  }
  expect(screen.getByRole('slider', { name: 'Where in the track' })).toHaveAttribute('aria-valuemax', '383')

  // The format: a click shows the signal path.
  fireEvent.click(screen.getByRole('button', { name: 'FLAC 16/44.1' }))
  const path = screen.getByRole('dialog', { name: 'Signal path' })
  expect(path).toHaveTextContent('Direct play: the file as it is, through Humpback')
  expect(path).toHaveTextContent('FLAC · 16-bit · 44.1 kHz')
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog', { name: 'Signal path' })).not.toBeInTheDocument()

  // What's fixed at the foot of the page moves up above the bar.
  expect(document.documentElement.style.getPropertyValue('--np-bottom')).toBe('76px')

  // The queue: what's playing, and what's next (a click plays it).
  fireEvent.click(screen.getByLabelText('Queue'))
  expect(screen.getByText('Karma Police')).toBeInTheDocument()
  await act(async () => fireEvent.click(screen.getByText('Karma Police')))
  expect(engine.getPlayerState().index).toBe(1)

  // Repeat goes all, one, off.
  fireEvent.click(screen.getByLabelText('Repeat'))
  expect(engine.getPlayerState().repeat).toBe('all')

  // Stop: the bar goes.
  fireEvent.click(screen.getByLabelText('Stop and close the player'))
  expect(screen.queryByLabelText('Now playing')).not.toBeInTheDocument()
  expect(document.documentElement.style.getPropertyValue('--np-bottom')).toBe('0px')
})

it('says on the bar when what plays isn’t recorded, and turns recording back on', async () => {
  const base = fetch as unknown as (input: Request) => Promise<Response>
  const saved: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/auth/me')
        return new Response(JSON.stringify({ id: 1, username: 'me', preferences: { player: { history: false } } }), {
          headers: { 'content-type': 'application/json' },
        })
      if (path === '/api/auth/me/preferences') {
        saved.push(await input.clone().json())
        return new Response(JSON.stringify({ id: 1, username: 'me', preferences: {} }), { headers: { 'content-type': 'application/json' } })
      }
      return base(input)
    }),
  )
  const { NowPlayingBar } = await import('./NowPlayingBar')
  const engine = await import('../player/engine')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlayingBar />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  const off = await screen.findByRole('button', { name: 'Not scrobbling' })
  fireEvent.click(off)
  await vi.waitFor(() => expect(saved.at(-1)).toMatchObject({ player: { history: true } }))
})

it('says when a track plays from a friend’s library, and whose in its tooltip', async () => {
  const { FriendBadge } = await import('./NowPlayingBar')
  const { container } = render(<FriendBadge item={{ ...item, friend: null } as never} />)
  expect(container).toBeEmptyDOMElement()
  cleanup()
  render(<FriendBadge item={{ ...item, friend: 'Away' } as never} big />)
  const pill = screen.getByText('Playing from friends’ library')
  expect(pill).toHaveClass('text-accent', 'text-[11px]')
  fireEvent.mouseEnter(pill)
  expect(await screen.findByText('From Away, a paired server')).toBeInTheDocument()
})

it('colours the line along the bar’s top as the sound curve is, with it turned on', async () => {
  const queue = (fetch as unknown as { getMockImplementation: () => (r: Request) => Promise<Response> }).getMockImplementation()
  const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
  let curve = true
  vi.mocked(fetch).mockImplementation(async (input) => {
    const url = (input as Request).url
    if (url.endsWith('/api/auth/me')) return json({ id: 1, name: 'me', preferences: { player: { sound_curve: curve } } })
    if (url.endsWith('/levels')) return json({ levels: Array.from({ length: 100 }, (_, i) => -30 + (i % 10)) })
    if (url.includes('/sonic/tracks/')) return json({ curves: { heavy: '0369', energy: '0099' } })
    return queue(input as Request)
  })
  const { NowPlayingBar } = await import('./NowPlayingBar')
  const engine = await import('../player/engine')
  const { container, unmount } = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlayingBar />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  // From calm green to energetic red, faded: the part to come faint.
  await vi.waitFor(() => expect(container.querySelector('.np-track')).toHaveAttribute('data-colours'))
  const gradient = container.querySelector('linearGradient')!
  expect(gradient.querySelectorAll('stop').length).toBeGreaterThan(10)
  expect(gradient.querySelector('stop')).toHaveAttribute('stop-color', 'rgb(76,187,108)')
  const id = gradient.id
  expect((container.querySelector('.np-played') as SVGElement).style.stroke).toBe(`url("#${id}")`)
  expect((container.querySelector('.np-track') as SVGElement).style.strokeOpacity).toBe('0.38')
  unmount()

  // Without it, the accent line as ever.
  curve = false
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlayingBar />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => new Promise((r) => setTimeout(r, 20)))
  expect(document.querySelector('linearGradient')).toBeNull()
  expect((document.querySelector('.np-played') as SVGElement).style.stroke).toBe('')
})
