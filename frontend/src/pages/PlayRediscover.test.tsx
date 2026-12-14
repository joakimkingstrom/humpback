import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const song = (item_key: number, title: string, extra: object = {}) => ({
  item_key,
  title,
  artist: 'Portishead',
  album: 'Dummy',
  album_item_key: 202,
  artist_item_key: 101,
  thumb: null,
  rating: 10,
  plays: 12,
  last_played_at: '2024-03-01T12:00:00Z',
  hidden: false,
  ...extra,
})
let queued: Record<string, unknown>[]

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  queued = []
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
      if (url.pathname === '/api/stats/rediscover')
        return json({
          forgotten: { total: 41, items: [song(304, 'Glory Box'), song(305, 'Roads'), song(306, 'Sour Times')] },
          unplayed: { total: 0, items: [] },
          disliked: { total: 1, items: [song(301, 'Karma Police', { rating: 2 })] },
          loved: 9,
          disliked_below: 4,
          forgotten_days: 365,
          hardly_played: 2,
          played_a_lot: 5,
        })
      if (url.pathname === '/api/libraries/1/player/queues' && input.method === 'POST') {
        queued.push(await input.json())
        return json({ queue_id: 9, version: 1, selected_item_id: 1, total: 0, shuffled: false, items: [] })
      }
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it("lists what's worth finding again, to play: from a track, all of it, or shuffled", async () => {
  const { PlayRediscoverPage } = await import('./PlayRediscover')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/rediscover']}>
        <PlayRediscoverPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const forgotten = await screen.findByRole('region', { name: 'Forgotten favourites' })
  expect(
    within(forgotten).getByText(/Rated 4½ stars or more, but not played for a year or more\. Showing the first 3 of 41\./),
  ).toBeTruthy()
  expect(
    within(forgotten)
      .getAllByRole('listitem')
      .map((li) => within(li).getByText(/Glory Box|Roads|Sour Times/).textContent),
  ).toEqual(['Glory Box', 'Roads', 'Sour Times'])
  // The other list says why it's empty, and has nothing to play.
  const unplayed = screen.getByRole('region', { name: 'Loved but hardly played' })
  expect(within(unplayed).getByText('None. Your highly rated tracks all get played.')).toBeTruthy()
  expect(within(unplayed).queryByRole('button', { name: /Play/ })).toBeNull()
  // Explore's third list (played a lot, rated low) isn't Play's business.
  expect(screen.queryByText('Karma Police')).toBeNull()

  fireEvent.click(within(forgotten).getByRole('button', { name: 'Play Roads' }))
  await waitFor(() => expect(queued.at(-1)).toMatchObject({ kind: 'songs', item_keys: [304, 305, 306], start_item_key: 305 }))
  fireEvent.click(within(forgotten).getByRole('button', { name: 'Shuffle Forgotten favourites' }))
  await waitFor(() => expect(queued.at(-1)).toMatchObject({ kind: 'songs', item_keys: [304, 305, 306], shuffle: true }))
})
