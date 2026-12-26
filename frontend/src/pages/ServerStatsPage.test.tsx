import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ServerStatsButton } from '../components/ServerStatsButton'
import { ServerStatsPage } from './ServerStatsPage'

let admin = true
let counted = true
let others = 2
let links = true
let saved: unknown[] = []
let spans: (string | null)[] = []

const PLAYING = [
  {
    user_id: 2,
    username: 'maja',
    thumb_url: null,
    player: 'p-1',
    library_id: 1,
    item_key: 21,
    title: 'Running Out of Time',
    artist: 'Paramore',
    album: 'This Is Why',
    year: 2023,
    thumb: null,
    state: 'playing',
    position_ms: 58_000,
    duration_ms: 196_000,
    quality: { original: false, text: 'AAC 256 kbps', source: 'FLAC 16-bit/44.1 kHz', kbps: 256 },
    client: 'Humpback for iPhone',
    subsonic: false,
    address: '83.249.12.7',
    network: 'wan',
    location: 'Gothenburg, Sweden',
    country_code: 'SE',
  },
  {
    user_id: 3,
    username: 'sam',
    thumb_url: null,
    player: 'subsonic:Substreamer',
    library_id: 1,
    item_key: 22,
    title: 'Glory Box',
    artist: 'Portishead',
    album: 'Dummy',
    year: 1994,
    thumb: null,
    state: 'paused',
    position_ms: 100_000,
    duration_ms: 306_000,
    quality: { original: true, text: 'FLAC 16-bit/44.1 kHz', source: null, kbps: 900 },
    client: 'Substreamer',
    subsonic: true,
    address: '192.168.1.24',
    network: 'lan',
    location: 'Local network',
    country_code: null,
  },
]

function stats() {
  return {
    playing: PLAYING,
    links: links
      ? [
          {
            id: 1,
            kind: 'tape',
            title: 'Desert Drive',
            subtitle: null,
            maker_id: 1,
            maker: 'owner',
            maker_thumb_url: null,
            listening: 2,
            countries: ['DE', 'SE'],
            quality: '256',
            sent_today: 310_000_000,
            bandwidth_mb: 2000,
            plays: 14,
          },
        ]
      : [],
    cores: 8,
    cpu: 12.4,
    memory: 6_100_000_000,
    memory_total: 16_000_000_000,
    streams: 3,
    kbps: 768,
    sent_today: 4_200_000_000,
    parts: [
      { part: 'web', cpu: 3.2, memory: 620_000_000, busy_minutes: 16, busy_from: 15 },
      { part: 'analyser', cpu: 40, memory: 1_900_000_000, note: '412' },
      { part: 'database', typical_ms: 1.4, slow_ms: 5.8, connections: 7, connections_max: 100 },
      { part: 'media', typical_ms: 12, slow_ms: 70, files_open: 2 },
      { part: 'cloudflare', requests: 1204, note: 'ARN', tunnel: true, connections: 4 },
    ],
    tailscale: { state: 'Running', online: 4, devices: 7, relay: 'sto', funnel: true, sent: 9_800_000_000, sent_today: 1_300_000_000 },
  }
}

beforeEach(() => {
  admin = true
  counted = true
  others = 2
  links = true
  saved = []
  spans = []
  localStorage.removeItem('server-stats-span')
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const request = typeof input === 'string' ? new Request(new URL(input, 'http://localhost')) : input
      const url = new URL(request.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/auth/me')
        return json({
          id: 1,
          username: 'owner',
          email: null,
          thumb_url: null,
          is_admin: admin,
          preferences: { server_stats_count: counted },
        })
      if (url.pathname === '/api/auth/me/preferences') {
        saved.push(await request.json())
        return json({})
      }
      if (url.pathname === '/api/libraries') return json([{ id: 5, name: 'Home', kind: 'own', is_owner: true, music_section_keys: [] }])
      if (url.pathname === '/api/server-stats') return json(stats())
      if (url.pathname === '/api/server-stats/streams') return json({ streams: 3, others })
      if (url.pathname === '/api/server-stats/history') {
        spans.push(url.searchParams.get('span'))
        return json({
          at: ['2026-12-20T11:55:00+00:00', '2026-12-20T12:00:00+00:00'],
          cpu: [null, 12],
          memory: [null, 6e9],
          memory_total: 16e9,
          mbps: [null, 0.8],
        })
      }
      if (url.pathname === '/api/server-stats/top') {
        const week = url.searchParams.get('period') === '7'
        return json(
          week
            ? [
                {
                  user_id: 2,
                  username: 'maja',
                  thumb_url: null,
                  scrobbles: 288,
                  hours: 17,
                  sent: 3_900_000_000,
                  top_artist: 'Paramore',
                  top_artist_share: 0.23,
                },
                {
                  user_id: 1,
                  username: 'owner',
                  thumb_url: null,
                  scrobbles: 402,
                  hours: 26.5,
                  sent: 1_000_000_000,
                  top_artist: 'Kyuss',
                  top_artist_share: 0.37,
                },
              ]
            : [],
        )
      }
      return json({})
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <ServerStatsButton />
        <Routes>
          <Route path="/server" element={<ServerStatsPage />} />
          <Route path="/" element={<p>Home</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Server stats', () => {
  it('shows what each person is playing, and how', async () => {
    renderAt('/server')
    expect(await screen.findByText('One playing, one paused · 256 kbit/s')).toBeTruthy()
    expect(screen.getByText('Running Out of Time', { exact: false })).toBeTruthy()
    // (The link's quality says it too.)
    expect(screen.getAllByText('AAC 256 kbps')).toHaveLength(2)
    expect(screen.getByText('Converted')).toBeTruthy()
    expect(screen.getByText('Original')).toBeTruthy()
    expect(screen.getByText('Gothenburg, Sweden')).toBeTruthy()
    expect(screen.getByText('Home network')).toBeTruthy()
    expect(screen.getByText('Subsonic')).toBeTruthy()
    expect(screen.getByText('83.249.12.7')).toBeTruthy()

    // As a list instead: remembered.
    fireEvent.click(screen.getByRole('button', { name: 'List' }))
    expect(screen.getByText('Bitrate')).toBeTruthy()
    expect(localStorage.getItem('server-stats-view')).toBe('list')
  })

  it('shows public links only while one is played', async () => {
    renderAt('/server')
    expect(await screen.findByText('Public links')).toBeTruthy()
    expect(screen.getByText('One being played · two listening')).toBeTruthy()
    expect(screen.getByText('Mix tape')).toBeTruthy()
    expect(screen.getByText('AAC 256 kbps', { selector: 'span.text-muted' })).toBeTruthy()
    cleanup()
    links = false
    renderAt('/server')
    await screen.findByText('Playing now')
    await screen.findByText('Running Out of Time', { exact: false })
    expect(screen.queryByText('Public links')).toBeNull()
  })

  it('shows the machine and the containers', async () => {
    renderAt('/server')
    expect(await screen.findByText('6.1')).toBeTruthy()
    expect(screen.getByText('of 16.0 GB')).toBeTruthy()
    expect(screen.getByText('412 tracks left')).toBeTruthy()
    // The web app kept things waiting for a quarter of the hour: in amber.
    expect(screen.getByText('Busy 16 min of 60').className).toContain('text-warn')
    expect(screen.getByText('7 of 100')).toBeTruthy()
    expect(screen.getByText('Connected')).toBeTruthy()
    expect(screen.getByText('1,204 requests in the last hour')).toBeTruthy()
    expect(screen.getByText('Tunnel connected')).toBeTruthy()
    expect(screen.getByText('Tunnel connections')).toBeTruthy()
    expect(screen.getByText('Files open')).toBeTruthy()
    expect(screen.getByText('Sent today')).toBeTruthy()
    expect(screen.getByText('1.3 GB')).toBeTruthy()
    // (No reading from the worker: no row for it.)
    expect(screen.queryByText('Worker')).toBeNull()
  })

  it('shows the host machine over the time span chosen, and keeps the choice', async () => {
    renderAt('/server')
    expect(await screen.findByText('Host machine')).toBeTruthy()
    await waitFor(() => expect(spans).toEqual(['24h']))
    expect(await screen.findByText(/Peak 12% in 24 hours/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '1 hour' }))
    await waitFor(() => expect(spans.at(-1)).toBe('1h'))
    expect(await screen.findByText(/Peak 12% in an hour/)).toBeTruthy()
    expect(localStorage.getItem('server-stats-span')).toBe('1h')
  })

  it('ranks the top listeners by what’s chosen', async () => {
    renderAt('/server')
    // (Not who their top artist is: how many of their scrobbles were that one artist's.)
    await screen.findByText('23%')
    expect(screen.getByText('37%')).toBeTruthy()
    expect(screen.queryByText('Kyuss')).toBeNull()
    const names = () => screen.getAllByText(/^(maja|owner)$/).map((n) => n.textContent)
    const ranked = () => names().slice(-2)
    expect(ranked()).toEqual(['owner', 'maja'])
    fireEvent.click(screen.getByRole('button', { name: /Data/ }))
    expect(ranked()).toEqual(['maja', 'owner'])
    fireEvent.click(screen.getByRole('button', { name: 'Today' }))
    expect(await screen.findByText('Nobody has listened in this time.')).toBeTruthy()
  })

  it('makes the icon beat while others play, a dot a stream, unless turned off', async () => {
    renderAt('/server')
    const icon = await screen.findByRole('link', { name: 'Server stats: 3 streams playing' })
    expect(icon.querySelector('svg.heartbeat')).toBeTruthy()
    // (The admin's own stream isn't one of them.)
    expect(icon.querySelectorAll('.heartbeat-dot')).toHaveLength(2)
    fireEvent.click(screen.getByRole('switch'))
    await waitFor(() => expect(saved.at(-1)).toMatchObject({ server_stats_count: false }))
  })

  it('keeps the icon still while only the admin plays', async () => {
    others = 0
    renderAt('/server')
    const icon = await screen.findByRole('link', { name: 'Server stats: 3 streams playing' })
    expect(icon.querySelector('svg.heartbeat')).toBeNull()
  })

  it('keeps the icon still when turned off', async () => {
    counted = false
    renderAt('/server')
    const icon = await screen.findByRole('link', { name: 'Server stats' })
    expect(icon.querySelector('svg.heartbeat')).toBeNull()
  })

  it('is for admins only', async () => {
    admin = false
    renderAt('/server')
    expect(await screen.findByText('Home')).toBeTruthy()
    expect(screen.queryByRole('link', { name: /Server stats/ })).toBeNull()
  })
})
