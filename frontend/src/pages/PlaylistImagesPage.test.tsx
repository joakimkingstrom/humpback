import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PlaylistImagesPage } from './PlaylistImagesPage'

const style = {
  background: 'gradient',
  pattern: 'stripes',
  colors: ['#f2ad45', '#d95926', '#3a1c4a'],
  font: 'Anton',
  text_color: '#ffffff',
  text_size: 'normal',
  text_case: 'upper',
  position: 'bottomleft',
  shadow: true,
  panel: false,
  tag: '',
}
let presets: Record<string, unknown>[] = []
const fetchMock = vi.fn()

beforeEach(() => {
  presets = [
    { id: 1, name: 'Amber night', style, is_default: true, for_gigs: false },
    { id: 2, name: 'Artist photo', style: { ...style, background: 'artist' }, is_default: false, for_gigs: true },
  ]
  fetchMock.mockImplementation(async (input: Request) => {
    const url = new URL(input.url)
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    if (url.pathname === '/api/servers')
      return json([
        {
          id: 1,
          machine_identifier: 'm',
          name: 'Home',
          is_owner: true,
          approved: true,
          connection_kind: 'local',
          music_section_keys: ['3'],
        },
      ])
    if (url.pathname === '/api/servers/1/sync')
      return json({
        active: null,
        last: null,
        last_sync_at: '2026-11-28T10:00:00Z',
        counts: { artists: 2, albums: 3, tracks: 30, rated_tracks: 0, plays: 0 },
        incremental_minutes: 30,
        full_days: 7,
      })
    if (url.pathname === '/api/artwork/fonts') return json([{ name: 'Display', fonts: ['Anton', 'Orbitron'] }])
    if (url.pathname === '/api/servers/1/playlist-art/presets') return json(presets)
    if (url.pathname === '/api/servers/1/playlist-art/presets/1' && input.method === 'PUT')
      return json({ ...presets[0], ...(await input.clone().json()) })
    if (url.pathname === '/api/servers/1/playlist-art/presets/2/role') {
      presets = presets.map((p) => ({ ...p, is_default: p.id === 2 }))
      return json(presets)
    }
    if (url.pathname === '/api/servers/1/playlist-art/preview') {
      const body = await input.clone().json()
      const long = body.title.length > 60
      return json({
        image: 'data:image/jpeg;base64,AAAA',
        fits: !long,
        shown: long ? 'SONGS ABOUT THE SEA…' : body.title.toUpperCase(),
        rows: 2,
        font_px: 132,
        photos: 0,
      })
    }
    return json([])
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

function renderPage() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <PlaylistImagesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const calls = (path: string, method = 'GET') =>
  fetchMock.mock.calls.map(([r]) => r as Request).filter((r) => new URL(r.url).pathname === path && r.method === method)

it('lists the presets, previews one, and says when a name is too long to read', async () => {
  renderPage()
  expect(await screen.findByRole('button', { name: /Amber night.*Default/ })).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('button', { name: /Artist photo.*Gigs/ })).toBeInTheDocument()
  expect(await screen.findByText('2 rows, letters 132 px tall of 1000', {}, { timeout: 2000 })).toBeInTheDocument()
  expect(await screen.findByText(/Too long to read: the image would say “SONGS ABOUT THE SEA…”/, {}, { timeout: 2000 })).toBeInTheDocument()
})

it('edits a preset (text size, font) and saves it', async () => {
  renderPage()
  const size = within(await screen.findByRole('group', { name: 'Text size' }))
  fireEvent.click(size.getByRole('button', { name: 'Larger' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Orbitron' }))
  // The preview is drawn again with the changes.
  await vi.waitFor(
    async () => {
      const sent = await Promise.all(calls('/api/servers/1/playlist-art/preview', 'POST').map((r) => r.clone().json()))
      expect(sent.some((b) => b.style.text_size === 'larger' && b.style.font === 'Orbitron')).toBe(true)
    },
    { timeout: 2000 },
  )
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await vi.waitFor(async () => {
    const [put] = calls('/api/servers/1/playlist-art/presets/1', 'PUT')
    expect((await put.clone().json()).style).toMatchObject({ text_size: 'larger', font: 'Orbitron' })
  })
})

it('asks the server for one picture of the name (the small ones are it, smaller), and again when it was too busy', async () => {
  let busy = 2
  const real = fetchMock.getMockImplementation()!
  fetchMock.mockImplementation(async (input: Request) => {
    if (new URL(input.url).pathname === '/api/servers/1/playlist-art/preview' && busy > 0) {
      busy--
      return new Response(JSON.stringify({ detail: 'Too many requests' }), { status: 429, headers: { 'content-type': 'application/json' } })
    }
    return real(input)
  })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PlaylistImagesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByText('2 rows, letters 132 px tall of 1000', {}, { timeout: 8000 })).toBeInTheDocument()
  expect(screen.queryByText('Too many requests')).toBeNull()
  // The name (once: the big one and the two small ones), and the three other names.
  const sent = await Promise.all(calls('/api/servers/1/playlist-art/preview', 'POST').map((r) => r.clone().json()))
  const named = new Set(sent.filter((b) => b.size === 600 || b.size === 160 || b.size === 120).map((b) => `${b.title}:${b.size}`))
  expect([...named].every((x) => x.endsWith(':600'))).toBe(true)
}, 15_000)

it('makes another preset the default, and keeps defaults from being deleted', async () => {
  renderPage()
  expect(await screen.findByRole('button', { name: 'Delete' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: /Artist photo.*Gigs/ }))
  expect(screen.getByRole('button', { name: 'Used for gigs' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Make the default' }))
  expect(await screen.findByRole('button', { name: 'The default' })).toBeDisabled()
})
