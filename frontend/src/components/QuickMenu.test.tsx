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
        if (url === '/api/libraries/5/ratings') return json({ item_key: 300, item_type: 'track', user_rating: 8 })
        return json({ id: 9, name: 'x' })
      }
      if (url === '/api/libraries/5/ratings/300') return json({ item_key: 300, item_type: 'track', user_rating: 6 })
      if (url === '/api/libraries/5/playlists') return json([{ id: 4, name: 'Rainy Sunday' }])
      if (url === '/api/libraries/5/library/albums/200')
        return json({ item_key: 200, title: 'OK Computer', tracks: [{ item_key: 300 }, { item_key: 301 }] })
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
  expect(posted).toEqual([{ url: '/api/libraries/5/playlists/4/songs', body: { item_keys: [300] } }])
})

it('makes a new playlist of an album’s songs', async () => {
  show()
  act(() => openQuickMenu({ kind: 'album', libraryId: 5, key: 200, title: 'OK Computer' }, { x: 10, y: 10 }))
  fireEvent.click(screen.getByRole('menuitem', { name: 'Add to a playlist' }))
  fireEvent.click(await screen.findByRole('menuitem', { name: 'A new playlist…' }))
  fireEvent.change(screen.getByRole('textbox', { name: 'The new playlist’s name' }), { target: { value: 'Mine' } })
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
  expect(posted).toEqual([{ url: '/api/libraries/5/ratings', body: { item_key: 300, rating: 8 } }])
  await waitFor(() => expect(screen.queryByRole('menu')).toBeNull())
})

it('says which of its choices open another site', () => {
  show()
  act(() => openQuickMenu({ kind: 'outside', libraryId: 5, title: 'Paramore' }, { x: 10, y: 10 }))
  // (An icon at the row’s end: the choice’s own, and the one that says it leaves the app.)
  for (const name of ['Open on Last.fm', 'Find gigs on Songkick'])
    expect(screen.getByRole('menuitem', { name }).querySelectorAll('svg')).toHaveLength(2)
})

const RULE = { way: 'everything', degrees: 0, everything: { added: [], left_out: [], left_out_alike: [] }, chosen: {} }

/** This server's library, with a My library of its own or not; what's asked of it. */
function mine({ made, on, inside = null }: { made: boolean; on: boolean; inside?: boolean | null }) {
  const asked: { method: string; url: string; body?: unknown }[] = []
  const out = { made, on, rule: RULE, radio_degrees: null, artists: 9, tracks: 90 }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      if (input.method !== 'GET') {
        asked.push({ method: input.method, url, body: input.method === 'PUT' ? await input.json() : undefined })
        return json({ ...out, made: true })
      }
      if (url === '/api/libraries')
        return json([{ id: 5, name: 'Home', kind: 'own', shared: 'none', my_library_made: made, my_library_on: on }])
      if (url === '/api/libraries/5/my-library') return json(out)
      if (url === '/api/libraries/5/library/artists/100') return json({ item_key: 100, title: 'Radiohead', in_my_library: inside })
      return json({ detail: 'no' }, 404)
    }),
  )
  show()
  act(() => openQuickMenu({ kind: 'artist', libraryId: 5, key: 100, title: 'Radiohead' }, { x: 10, y: 10 }))
  return asked
}

it('excludes an artist from My library, and undoes it', async () => {
  const asked = mine({ made: true, on: true, inside: true })
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Exclude from my library' }))
  expect(await screen.findByText('Left out Radiohead')).toBeTruthy()
  expect(asked).toEqual([{ method: 'PUT', url: '/api/libraries/5/my-library/artists/100', body: { choice: 'left_out' } }])
  fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
  await waitFor(() => expect(asked[1]).toMatchObject({ url: '/api/libraries/5/my-library', body: { rule: { way: 'everything' } } }))
})

it('adds one who isn’t in My library', async () => {
  const asked = mine({ made: true, on: true, inside: false })
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Add to my library' }))
  expect(await screen.findByText('Added Radiohead to My library')).toBeTruthy()
  expect(screen.queryByRole('menuitem', { name: 'Exclude from my library' })).toBeNull()
  expect(asked).toEqual([{ method: 'PUT', url: '/api/libraries/5/my-library/artists/100', body: { choice: 'added' } }])
})

it('makes My library of everything but the artist, for someone without one', async () => {
  const asked = mine({ made: false, on: false })
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Exclude from my library' }))
  expect(await screen.findByText('Left out Radiohead, and switched to My library')).toBeTruthy()
  expect(asked).toMatchObject([
    { method: 'PUT', url: '/api/libraries/5/my-library', body: { rule: { way: 'everything', everything: { left_out: [100] } } } },
  ])
  fireEvent.click(screen.getByRole('button', { name: 'Undo' }))
  await waitFor(() => expect(asked[1]).toMatchObject({ method: 'DELETE', url: '/api/libraries/5/my-library' }))
})
