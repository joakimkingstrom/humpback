import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { FlowMode } from '../albumViews'
import { AlbumFlow } from './AlbumFlow'

const albums = Array.from({ length: 30 }, (_, i) => ({
  rating_key: 500 + i,
  title: `Album ${i + 1}`,
  thumb: null,
  year: 1990 + i,
  release_type: i === 1 ? 'EP' : 'Album',
  user_rating: null,
  plays: i === 1 ? 1 : 12,
  artist_rating_key: 900,
  artist_title: 'Portishead',
}))
let asked: URL[] = []

beforeEach(() => {
  asked = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      asked.push(url)
      const keys = url.searchParams.getAll('albums').map(Number)
      const body = { albums: keys.map((k) => ({ rating_key: k, tracks: [{ title: 'Roads', duration_ms: 302_000, disc: 1, number: 1 }] })) }
      return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderFlow(mode: FlowMode = 'stage', loadMore = vi.fn(), list = albums, remember?: string) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/library/albums']}>
        <Routes>
          <Route path="/library/albums" element={<AlbumFlow serverId={1} albums={list} total={120} mode={mode} hasMore loadMore={loadMore} remember={remember} />} />
          <Route path="/library/albums/:key" element={<p>the album page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const stage = (mode = 'on a stage') => screen.getByRole('region', { name: `Albums, ${mode}` })

it('moves through the albums with the keys anywhere on the page, saying which one it is', () => {
  renderFlow()
  expect(screen.getByRole('link', { name: 'Album 1' })).toHaveAttribute('href', '/library/albums/500')
  expect(screen.getByText('1 of 120')).toBeInTheDocument()
  // Quick presses all count; no need to click the albums first.
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  expect(screen.getByRole('link', { name: 'Album 3' })).toBeInTheDocument()
  fireEvent.keyDown(document.body, { key: 'ArrowLeft' })
  expect(screen.getByRole('link', { name: 'Album 2' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Portishead' }).parentElement).toHaveTextContent(/Portishead.*1991 · EP · 1 play$/)
  fireEvent.keyDown(document.body, { key: 'End' })
  expect(screen.getByText('30 of 120')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Previous album' }))
  expect(screen.getByText('29 of 120')).toBeInTheDocument()
})

it('leaves the keys alone while typing', () => {
  renderFlow()
  const field = document.createElement('input')
  document.body.appendChild(field)
  fireEvent.keyDown(field, { key: 'ArrowRight' })
  expect(screen.getByText('1 of 120')).toBeInTheDocument()
  field.remove()
})

it('asks for more of the library before the end of what is loaded', () => {
  const loadMore = vi.fn()
  renderFlow('stage', loadMore)
  expect(loadMore).not.toHaveBeenCalled()
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  expect(loadMore).toHaveBeenCalled()
})

it('brings a clicked album to the front, and opens the one in front', () => {
  renderFlow('crate')
  const third = stage('as a crate of records').querySelector('[data-index="2"]')!
  fireEvent.pointerDown(third, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
  fireEvent.pointerUp(third, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
  expect(screen.getByText('3 of 120')).toBeInTheDocument()
  fireEvent.keyDown(document.body, { key: 'Enter' })
  expect(screen.getByText('the album page')).toBeInTheDocument()
})

it('asks for the track lists of the albums in the crate, for the backs of the sleeves', async () => {
  renderFlow('crate')
  await vi.waitFor(() => expect(asked.some((u) => u.pathname === '/api/servers/1/library/tracklists')).toBe(true))
  const lists = asked.find((u) => u.pathname === '/api/servers/1/library/tracklists')!
  expect(lists.searchParams.getAll('albums').slice(0, 3)).toEqual(['500', '501', '502'])
  // Wear: shown under the album in the crate.
  expect(screen.getByText('1990 · 12 plays')).toBeInTheDocument()
  expect(screen.getByText('1990 · 12 plays').parentElement?.querySelector('.bg-accent')).not.toBeNull()
})

it('moves with the slider', () => {
  renderFlow()
  fireEvent.change(screen.getByRole('slider', { name: 'Move through the albums' }), { target: { value: '9' } })
  expect(screen.getByRole('link', { name: 'Album 10' })).toBeInTheDocument()
})

it('comes back to the album it was on, from the album and back', () => {
  renderFlow('stage', vi.fn(), albums, 'test-list')
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  expect(screen.getByText('12 of 120')).toBeInTheDocument()
  fireEvent.keyDown(document.body, { key: 'Enter' })
  expect(screen.getByText('the album page')).toBeInTheDocument()
  cleanup()
  // Back: the same list, in the crate too.
  renderFlow('crate', vi.fn(), albums, 'test-list')
  expect(screen.getByText('12 of 120')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Album 12' })).toBeInTheDocument()
  cleanup()
  // Another list starts at its first album.
  renderFlow('stage', vi.fn(), albums, 'another-list')
  expect(screen.getByText('1 of 120')).toBeInTheDocument()
})

it('loads more of the list to come back to an album further on', () => {
  renderFlow('stage', vi.fn(), albums, 'long-list')
  fireEvent.keyDown(document.body, { key: 'End' })
  expect(screen.getByText('30 of 120')).toBeInTheDocument()
  cleanup()
  // Only the first 20 loaded this time: more is asked for, then it goes there.
  const loadMore = vi.fn()
  const { rerender } = renderFlow('stage', loadMore, albums.slice(0, 20), 'long-list')
  expect(loadMore).toHaveBeenCalled()
  rerender(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/library/albums']}>
        <Routes>
          <Route path="/library/albums" element={<AlbumFlow serverId={1} albums={albums} total={120} mode="stage" hasMore loadMore={loadMore} remember="long-list" />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(screen.getByText('30 of 120')).toBeInTheDocument()
})
