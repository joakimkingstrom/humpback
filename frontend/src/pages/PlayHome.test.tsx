import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PlayHomePage } from './PlayHome'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let prefs: Record<string, unknown>
let saved: Record<string, unknown>[]
const albums = Array.from({ length: 8 }, (_, i) => ({ rating_key: 200 + i, title: `Album ${i}`, subtitle: 'Massive Attack', thumb: null }))

beforeEach(() => {
  prefs = { play_home: ['added', 'yearago'], play_home_sizes: { added: 's' } }
  saved = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/servers') return json([{ id: 1, machine_identifier: 'x', name: 'Home', is_owner: true, approved: true, connection_kind: 'local', music_section_keys: ['3'], last_connected_at: null }])
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', preferences: prefs })
      if (url.pathname === '/api/auth/me/preferences') {
        const body = await input.json()
        saved.push(body)
        prefs = body
        return json({ id: 1, username: 'me', preferences: prefs })
      }
      if (url.pathname.endsWith('/library/recent')) return json(albums.slice(0, Number(url.searchParams.get('limit'))))
      if (url.pathname === '/api/stats/overview') return json({ top_albums: [], top_artists: [], top_tracks: [] })
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <PlayHomePage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('shows each widget in its own card, at its size', async () => {
  show()
  const added = await screen.findByRole('region', { name: 'Recently added' })
  expect(added.className).toContain('rounded-2xl')
  // Small: eight covers (medium would be six).
  await waitFor(() => expect(within(added).getAllByRole('listitem')).toHaveLength(8))
  expect(await within(screen.getByRole('region', { name: 'A year ago' })).findByText('Nothing played this week last year.')).toBeTruthy()
})

it('edits in place: add at the top, size, and reset (asked first)', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: "Change what's here" }))
  // "Add a widget" comes before the widgets.
  const add = screen.getByRole('button', { name: /Add a widget/ })
  const first = screen.getByRole('region', { name: 'Recently added' })
  expect(add.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  fireEvent.click(add)
  fireEvent.click(screen.getByRole('menuitem', { name: /On repeat/ }))
  await waitFor(() => expect(saved.at(-1)?.play_home).toEqual(['repeat', 'added', 'yearago']))

  fireEvent.click(within(screen.getByRole('group', { name: "Recently added's size" })).getByRole('button', { name: 'Large' }))
  await waitFor(() => expect(saved.at(-1)?.play_home_sizes).toEqual({ added: 'l' }))

  fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
  const dialog = screen.getByRole('dialog', { name: 'Reset your home?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Reset' }))
  await waitFor(() => expect(saved.at(-1)).toMatchObject({ play_home: null, play_home_sizes: {} }))
})
