import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SONIVERSE_KEY } from '../player/shortcuts'
import { fakeCanvas } from '../soniverse/testCanvas'
import { SharePage } from './SharePage'
import { SoniversePage } from './SoniversePage'

let map: unknown = null
let linksOn = false
const asked: { method: string; path: string; body: unknown }[] = []
const LINK = {
  id: 7,
  token: 'tok',
  kind: 'soniverse',
  item_key: 1,
  title: 'Soniverse',
  subtitle: null,
  created_at: '2026-12-19T12:00:00Z',
  expires_at: null,
  revoked_at: null,
  plays: 0,
  by: 'me',
  soniverse: { names: true, tracks: true },
}

beforeEach(() => {
  localStorage.clear()
  linksOn = false
  asked.length = 0
  fakeCanvas()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      const method = typeof input === 'string' ? 'GET' : input.method
      const sent = typeof input !== 'string' && method !== 'GET' ? await input.clone().json() : null
      asked.push({ method, path: url.pathname, body: sent })
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      switch (url.pathname) {
        case '/api/sharing':
          return json({
            enabled: linksOn,
            can_enable: true,
            addresses: [{ url: 'https://music.example.com', source: 'APP_URL', https: true }],
            address: 'https://music.example.com',
            expiry: 'never',
            bandwidth_mb: null,
            quality: 'original',
          })
        case '/api/shares':
          return json([])
        case '/api/libraries/1/shares':
          return json(LINK)
        case '/api/s/tok':
          return json({
            kind: 'soniverse',
            title: 'Soniverse',
            artist: null,
            year: null,
            by: 'alex',
            expires_at: null,
            tracks: [],
            soniverse: { names: false, tracks: false },
          })
        case '/api/s/tok/soniverse':
          return json(map)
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

  it('fills the window where the browser has no fullscreen for it (an iPhone’s)', async () => {
    map = { state: 'ready', artists: [artist(1, 'Radiohead', 'rock')], missing: 0 }
    show()
    fireEvent.click(await screen.findByRole('button', { name: 'Fullscreen (F)' }))
    const leave = screen.getByRole('button', { name: 'Leave fullscreen (F)' })
    expect(leave.closest('.fixed.inset-0')).not.toBeNull()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.getByRole('button', { name: 'Fullscreen (F)' }).closest('.fixed.inset-0')).toBeNull()
  })

  it('goes to the artist at the centre', async () => {
    map = {
      state: 'ready',
      artists: [artist(1, 'Radiohead', 'rock'), artist(2, 'Portishead', 'electronic'), artist(3, 'Muse', 'rock')],
      missing: 0,
    }
    show()
    fireEvent.click(await screen.findByRole('button', { name: 'Go to the artist at the centre' }))
    // (In a row: Radiohead, Portishead, Muse. Portishead's in the middle.)
    expect(await screen.findByRole('heading', { name: 'Portishead' })).toBeInTheDocument()
  })

  it('on a phone: hides the genres, with a button to show them, and says how to use fingers', async () => {
    const wide = window.matchMedia
    window.matchMedia = ((query: string) => ({
      matches: query.includes('max-width') || query.includes('coarse'),
      media: query,
    })) as typeof window.matchMedia
    try {
      map = {
        state: 'ready',
        artists: [{ ...artist(1, 'Radiohead', 'rock'), near: [2] }, artist(2, 'Portishead', 'electronic')],
        missing: 0,
      }
      show()
      const button = await screen.findByRole('button', { name: 'Show the genres' })
      // (Told how to use it with fingers.)
      expect(screen.getByText(/pinch to zoom/)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Rock/ })).toBeNull()
      fireEvent.click(button)
      expect(screen.getByRole('button', { name: /Rock/ })).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: 'Hide the genres' }))
      expect(screen.queryByRole('button', { name: /Rock/ })).toBeNull()
      // An artist's card: who they sound like folded away, to open.
      fireEvent.change(screen.getByRole('combobox', { name: 'Find an artist on the map' }), { target: { value: 'radio' } })
      fireEvent.click(screen.getByRole('option', { name: /Radiohead/ }).querySelector('button')!)
      const alike = await screen.findByRole('button', { name: 'Sounds most like' })
      expect(alike).toHaveAttribute('aria-expanded', 'false')
      fireEvent.click(alike)
      expect(alike).toHaveAttribute('aria-expanded', 'true')
    } finally {
      window.matchMedia = wide
    }
  })
})

describe('Sharing the soniverse', () => {
  it('makes a link with what it shows', async () => {
    map = { state: 'ready', artists: [artist(1, 'Radiohead', 'rock'), artist(2, 'Portishead', 'electronic')], missing: 0 }
    linksOn = true
    show()
    fireEvent.click(await screen.findByRole('button', { name: 'Share your soniverse' }))
    expect(await screen.findByRole('dialog', { name: /Share your soniverse/ })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('switch', { name: 'Show how many tracks each artist has' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Create a link' }))
    expect(await screen.findByRole('textbox', { name: 'The link' })).toHaveValue('https://music.example.com/s/tok')
    const made = asked.find((a) => a.method === 'POST' && a.path === '/api/libraries/1/shares')
    expect(made?.body).toEqual({ kind: 'soniverse', item_key: 0, expiry: 'never', soniverse: { names: true, tracks: true } })
    expect(screen.getByRole('button', { name: 'Stop sharing' })).toBeInTheDocument()
  })

  it('has no share button while public links are off', async () => {
    map = { state: 'ready', artists: [artist(1, 'Radiohead', 'rock')], missing: 0 }
    show()
    expect(await screen.findByText('1 artist')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Share your soniverse' })).not.toBeInTheDocument()
  })

  it('shows a visitor the map without what the link leaves out', async () => {
    map = { state: 'ready', artists: [artist(0, '', 'rock'), artist(1, '', 'electronic')], missing: 0 }
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/s/tok']}>
          <Routes>
            <Route path="/s/:token" element={<SharePage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('heading', { name: 'alex’s soniverse' })).toBeInTheDocument()
    expect(await screen.findByText('2 artists')).toBeInTheDocument()
    // No names: nothing to find them by, and no switch for them.
    expect(screen.queryByRole('combobox', { name: 'Find an artist on the map' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /artist names/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Share your soniverse' })).not.toBeInTheDocument()
    // Nothing that needs signing in.
    expect(asked.map((a) => a.path).filter((p) => !p.startsWith('/api/s/'))).toEqual([])
  })
})
