import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { CollectionPage, CollectionsPage } from './CollectionsPage'

const LIBRARY = {
  id: 1,
  machine_identifier: 'm',
  name: 'Home',
  is_owner: true,
  approved: true,
  connection_kind: 'local',
  kind: 'own',
  music_section_keys: ['own'],
}
const rainy = { id: 7, title: 'Rainy days', summary: 'Slow ones', kind: 'album', count: 2, thumb: null, mine: true }
const items = [
  { item_key: 201, title: 'Dummy', thumb: null, subtitle: 'Portishead', artist_item_key: 101, year: 1994 },
  { item_key: 200, title: 'OK Computer', thumb: null, subtitle: 'Radiohead', artist_item_key: 100, year: 1997 },
]
let calls: { call: string; body?: unknown }[] = []
let collection = { ...rainy }

beforeEach(() => {
  calls = []
  collection = { ...rainy }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call: `${input.method} ${path}`, body })
      const json = (b: unknown, status = 200) =>
        new Response(JSON.stringify(b), { status, headers: { 'content-type': 'application/json' } })
      if (path === '/api/libraries') return json([LIBRARY])
      if (path === '/api/libraries/1/collections' && input.method === 'POST')
        return json({ ...rainy, id: 8, title: (body as { title: string }).title, count: 0, summary: null }, 201)
      if (path === '/api/libraries/1/collections') return json([collection])
      if (path === '/api/libraries/1/collections/7' && input.method === 'GET') return json({ collection, items })
      if (path === '/api/libraries/1/collections/7' && input.method === 'PATCH') return json(collection)
      if (path === '/api/libraries/1/collections/7' && input.method === 'DELETE') return new Response(null, { status: 204 })
      return json({})
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show(at: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="/library/collections" element={<CollectionsPage />} />
          <Route path="/library/collections/:id" element={<CollectionPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('lists the collections and makes a new one of the kind chosen', async () => {
  show('/library/collections')
  expect(await screen.findByText('Rainy days')).toBeTruthy()
  expect(screen.getByText('2 albums')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('A new collection’s name'), { target: { value: 'Bands' } })
  fireEvent.click(screen.getByRole('button', { name: 'Artists' }))
  fireEvent.click(screen.getByRole('button', { name: 'Create collection' }))
  await waitFor(() => expect(calls.some((c) => c.call === 'POST /api/libraries/1/collections')).toBe(true))
  expect(calls.find((c) => c.call === 'POST /api/libraries/1/collections')!.body).toEqual({ title: 'Bands', kind: 'artist', item_keys: [] })
})

it('shows what’s in one, puts it in order, and removes it', async () => {
  show('/library/collections/7')
  expect(await screen.findByRole('heading', { name: 'Rainy days' })).toBeTruthy()
  expect(screen.getByText('Slow ones')).toBeTruthy()
  expect(screen.getByText('Collection · 2 albums')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Put in order' }))
  fireEvent.click(screen.getByRole('button', { name: 'Move OK Computer up' }))
  await waitFor(() => expect(calls.some((c) => c.call === 'PATCH /api/libraries/1/collections/7')).toBe(true))
  expect(calls.find((c) => c.call === 'PATCH /api/libraries/1/collections/7')!.body).toEqual({ item_keys: [200, 201] })
  fireEvent.click(screen.getByRole('button', { name: 'Remove the collection' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Remove it' }))
  await waitFor(() => expect(calls.some((c) => c.call === 'DELETE /api/libraries/1/collections/7')).toBe(true))
})

it('has nothing to change in someone else’s', async () => {
  collection = { ...rainy, mine: false }
  show('/library/collections/7')
  expect(await screen.findByRole('heading', { name: 'Rainy days' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Rename it' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Remove the collection' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Play Rainy days' })).toBeTruthy()
})
