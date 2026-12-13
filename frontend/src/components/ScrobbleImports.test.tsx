import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ScrobbleImports } from './ScrobbleImports'
import { useStepHolds } from '../getStarted'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const job = (over: object) => ({
  id: 4,
  source: 'spotify',
  username: 'my_spotify_data.zip',
  status: 'succeeded',
  window_from: null,
  window_to: '2026-12-13T10:00:00Z',
  created_at: '2026-12-13T10:00:00Z',
  started_at: '2026-12-13T10:00:00Z',
  finished_at: '2026-12-13T10:00:00Z',
  progress: { done: 3, total: 3 },
  stats: { added: 2, existing: 1, no_artist: 0 },
  error: null,
  ...over,
})
let uploads: string[]
let maloja: { active: unknown }

beforeEach(() => {
  uploads = []
  maloja = { active: null }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string, init?: RequestInit) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://x')
      if (url.pathname === '/api/auth/me') return json({ is_admin: true })
      if (url.pathname === '/api/listens/lastfm') return json({ available: false, username: null, active: null, last: null })
      if (url.pathname === '/api/admin/lastfm') return json({ configured: false })
      if (url.pathname === '/api/admin/services') return json([])
      if (url.pathname === '/api/listens/imports/maloja') return json({ available: true, username: null, last: null, ...maloja })
      if (url.pathname.startsWith('/api/listens/imports/') && url.pathname.endsWith('/file')) {
        uploads.push(`${url.pathname}?${url.searchParams.get('name')}:${(init?.body as File | undefined)?.name}`)
        return json(job({}), 201)
      }
      if (url.pathname.startsWith('/api/listens/imports/')) return json({ available: true, username: null, active: null, last: null })
      return json({})
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function Holds() {
  return <output aria-label="holds">{Object.values(useStepHolds()).join('|')}</output>
}

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ScrobbleImports />
        <Holds />
      </MemoryRouter>
    </QueryClientProvider>,
  )

it('asks where from first, then sets that one up: Last.fm’s key for an admin when there’s none', async () => {
  show()
  expect(screen.getAllByRole('radio').map((r) => r.querySelector('span')?.textContent)).toEqual([
    'Last.fm',
    'ListenBrainz',
    'Libre.fm',
    'Maloja',
    'Spotify',
    'Apple Music',
  ])
  expect(screen.queryByText('Import from Last.fm')).toBeNull()
  fireEvent.click(screen.getByRole('radio', { name: /Last\.fm/ }))
  expect(await screen.findByText('Import from Last.fm')).toBeTruthy()
  expect(await screen.findByText('Last.fm API')).toBeTruthy()
})

it('reads a data export’s file', async () => {
  show()
  fireEvent.click(screen.getByRole('radio', { name: /Spotify/ }))
  expect(await screen.findByText(/Extended streaming history/)).toBeTruthy()
  const file = new File(['{}'], 'my_spotify_data.zip')
  fireEvent.change(screen.getByLabelText('Choose the file'), { target: { files: [file] } })
  await waitFor(() => expect(uploads).toEqual(['/api/listens/imports/spotify/file?my_spotify_data.zip:my_spotify_data.zip']))
})

it('holds nothing while an import runs: it carries on by itself', async () => {
  maloja = { active: job({ source: 'maloja', status: 'running', username: 'http://maloja.local:42010' }) }
  show()
  fireEvent.click(screen.getByRole('radio', { name: /Maloja/ }))
  expect(await screen.findByText(/Importing http:\/\/maloja\.local:42010/)).toBeTruthy()
  expect(screen.getByLabelText('holds').textContent).toBe('')
})
