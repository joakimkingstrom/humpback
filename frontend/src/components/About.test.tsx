import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { About } from './AboutLyrics'
import type { QueueItem } from '../api/player'

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
const artist = (key: number, title: string, summary: string) => ({
  rating_key: key,
  title,
  country: null,
  summary,
  similar: [],
  tags: [],
  thumb: null,
  art: null,
})
const item = (over: Partial<QueueItem>) =>
  ({
    item_id: 1,
    rating_key: 500,
    title: 'Over the Rainbow',
    artist: 'Chet Baker',
    album: 'Jazz After Dinner',
    album_rating_key: 300,
    artist_rating_key: 100,
    duration_ms: 200_000,
    thumb: null,
    ...over,
  }) as QueueItem

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/servers/1/library/artists/100') return json(artist(100, 'Various Artists', ''))
      if (url.pathname === '/api/servers/1/library/artists/200') return json(artist(200, 'Chet Baker', 'An American trumpeter.'))
      if (url.pathname === '/api/servers/1/library/search')
        return json({
          artists:
            url.searchParams.get('q') === 'Chet Baker'
              ? [
                  { rating_key: 201, title: 'Chet Baker Quartet', thumb: null, subtitle: null },
                  { rating_key: 200, title: 'Chet Baker', thumb: null, subtitle: null },
                ]
              : [],
          albums: [],
          songs: [],
        })
      if (url.pathname.endsWith('/members')) return json({ status: 'none', members: [] })
      if (url.pathname === '/api/servers/1/library/albums/300')
        return json({
          rating_key: 300,
          title: 'Jazz After Dinner',
          year: 2021,
          summary: null,
          tracks: [],
          critic_rating: null,
          user_rating: null,
          plays: 0,
        })
      return json({})
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show(it: QueueItem) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <About serverId={1} item={it} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('is about a compilation track’s own artist, not Various Artists', async () => {
  show(item({}))
  expect(await screen.findByText('An American trumpeter.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Chet Baker' })).toBeTruthy()
  expect(screen.queryByText('Various Artists')).toBeNull()
})

it('stays with the album’s artist when the track’s own isn’t in the library', async () => {
  show(item({ artist: 'Somebody Unknown' }))
  expect(await screen.findByRole('button', { name: 'Various Artists' })).toBeTruthy()
})
