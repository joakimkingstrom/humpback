import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { QuickMenu } from './QuickMenu'
import { closeQuickMenu, openQuickMenu } from '../player/quickMenu'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let posted: { url: string; body: unknown }[] = []

beforeEach(() => {
  posted = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      if (input.method === 'POST') {
        posted.push({ url, body: await input.json() })
        if (url === '/api/libraries/5/ratings') return json({ rating_key: 300, item_type: 'track', user_rating: 8 })
        return json({ id: 9, name: 'x' })
      }
      if (url === '/api/libraries/5/ratings/300') return json({ rating_key: 300, item_type: 'track', user_rating: 6 })
      if (url === '/api/libraries/5/playlists') return json([{ id: 4, name: 'Rainy Sunday' }])
      if (url === '/api/libraries/5/library/albums/200')
        return json({ rating_key: 200, title: 'OK Computer', tracks: [{ rating_key: 300 }, { rating_key: 301 }] })
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  act(() => closeQuickMenu())
  cleanup()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <QuickMenu />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('adds a song to one of your playlists', async () => {
  show()
  act(() => openQuickMenu({ kind: 'song', libraryId: 5, key: 300, title: 'Airbag' }, { x: 10, y: 10 }))
  fireEvent.click(screen.getByRole('menuitem', { name: 'Add to a playlist' }))
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Rainy Sunday' }))
  expect(await screen.findByText('Added to Rainy Sunday')).toBeTruthy()
  expect(posted).toEqual([{ url: '/api/libraries/5/playlists/4/songs', body: { rating_keys: [300] } }])
})

it("makes a new playlist of an album's songs", async () => {
  show()
  act(() => openQuickMenu({ kind: 'album', libraryId: 5, key: 200, title: 'OK Computer' }, { x: 10, y: 10 }))
  fireEvent.click(screen.getByRole('menuitem', { name: 'Add to a playlist' }))
  fireEvent.click(await screen.findByRole('menuitem', { name: 'A new playlist…' }))
  fireEvent.change(screen.getByRole('textbox', { name: "The new playlist's name" }), { target: { value: 'Mine' } })
  fireEvent.click(screen.getByRole('button', { name: 'Make it' }))
  await waitFor(() => expect(posted).toHaveLength(1))
  expect(posted[0]).toMatchObject({
    url: '/api/libraries/5/playlists',
    body: { name: 'Mine', definition: { tracks: [300, 301], order: 'listed' } },
  })
  expect(await screen.findByText('Added to Mine')).toBeTruthy()
})

it('rates from the top of the menu, then closes', async () => {
  show()
  act(() => openQuickMenu({ kind: 'song', libraryId: 5, key: 300, title: 'Airbag' }, { x: 10, y: 10 }))
  const stars = screen.getByRole('slider', { name: 'Rate the track' })
  await waitFor(() => expect(stars.getAttribute('aria-valuenow')).toBe('3'))
  fireEvent.keyDown(stars, { key: '4' })
  expect(await screen.findByRole('img', { name: 'Saved' })).toBeTruthy()
  expect(posted).toEqual([{ url: '/api/libraries/5/ratings', body: { rating_key: 300, rating: 8 } }])
  await waitFor(() => expect(screen.queryByRole('menu')).toBeNull())
})

it('says which of its choices open another site', () => {
  show()
  act(() => openQuickMenu({ kind: 'outside', libraryId: 5, title: 'Paramore' }, { x: 10, y: 10 }))
  // (An icon at the row's end: the choice's own, and the one that says it leaves the app.)
  for (const name of ['Open on Last.fm', 'Find gigs on Songkick'])
    expect(screen.getByRole('menuitem', { name }).querySelectorAll('svg')).toHaveLength(2)
})
