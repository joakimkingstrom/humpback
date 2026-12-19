import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SONIVERSE_KEY } from '../player/shortcuts'
import { fakeCanvas } from '../soniverse/testCanvas'
import { SoniversePage } from './SoniversePage'

let map: unknown = null

beforeEach(() => {
  localStorage.clear()
  fakeCanvas()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      switch (url.pathname) {
        case '/api/auth/me':
          return json({ id: 1, username: 'me', email: null, thumb_url: null, is_admin: false, preferences: {} })
        case '/api/libraries':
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
        case '/api/libraries/1/sync':
          return json({
            active: null,
            last: null,
            last_sync_at: null,
            counts: { artists: 3, albums: 4, tracks: 6, rated_tracks: 0, plays: 0 },
          })
        case '/api/libraries/1/soniverse':
          return json(map)
      }
      return new Response('{}', { status: 404 })
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <SoniversePage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const artist = (key: number, name: string, genre: string) => ({
  key,
  name,
  tracks: 4,
  genre,
  style: null,
  p3: [key / 100, 0, 0],
  p2: [key / 100, 0],
  crowd3: 0.2,
  crowd2: 0.2,
  near: [],
})

describe('Library → Soniverse', () => {
  it('says why a library that isn’t Humpback’s own has none', async () => {
    map = { state: 'unavailable', artists: [], missing: 0 }
    show()
    expect(await screen.findByText(/This library isn’t one of Humpback’s own/)).toBeInTheDocument()
  })

  it('says when it’s still on its way', async () => {
    map = { state: 'waiting', artists: [], missing: 12 }
    show()
    expect(await screen.findByText(/Your soniverse is on its way/)).toBeInTheDocument()
  })

  it('shows the artists, their genres, and switches the names', async () => {
    map = {
      state: 'ready',
      artists: [artist(1, 'Radiohead', 'rock'), artist(2, 'Portishead', 'electronic'), artist(3, 'Muse', 'rock')],
      missing: 1,
    }
    show()
    expect(await screen.findByText('3 artists')).toBeInTheDocument()
    expect(screen.getByText('1 not on the map yet')).toBeInTheDocument()
    const rock = screen.getByRole('button', { name: /Rock/ })
    expect(rock).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(rock)
    expect(rock).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByText('1 artist')).toBeInTheDocument()
    // Names: the button, and the shortcut.
    const names = screen.getByRole('button', { name: 'Hide artist names (A)' })
    fireEvent.click(names)
    expect(screen.getByRole('button', { name: 'Show artist names (A)' })).toHaveAttribute('aria-pressed', 'false')
    act(() => void window.dispatchEvent(new CustomEvent(SONIVERSE_KEY, { detail: 'soniverseNames' })))
    expect(screen.getByRole('button', { name: 'Hide artist names (A)' })).toHaveAttribute('aria-pressed', 'true')
    // Finding an artist.
    fireEvent.change(screen.getByRole('combobox', { name: 'Find an artist on the map' }), { target: { value: 'port' } })
    fireEvent.click(screen.getByRole('option', { name: /Portishead/ }).querySelector('button')!)
    expect(await screen.findByRole('heading', { name: 'Portishead' })).toBeInTheDocument()
  })
})
