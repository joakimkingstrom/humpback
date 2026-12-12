import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { SoundQualityDialog } from './SoundQualityDialog'

const album = (rating_key: number, title: string, extra: object = {}) => ({
  rating_key,
  title,
  artist: 'Radiohead',
  year: 1997,
  tracks: 12,
  cutoff_hz: 16_008,
  clipped_share: 0,
  ...extra,
})

let found: unknown

beforeEach(() => {
  found = {
    tracks: 20_700,
    lossy: [album(200, 'OK Computer')],
    clipped: [album(201, 'OKNOTOK', { year: 2017, cutoff_hz: 22_000, clipped_share: 0.0213 })],
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/libraries/1/files/sound-quality') return json(found)
      return json({ detail: 'Not found' }, 404)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderDialog() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <SoundQualityDialog libraryId={1} onClose={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('lists lossless albums that look made from lossy files, and clipped ones', async () => {
  renderDialog()
  expect(await screen.findByText('Radiohead · OK Computer')).toBeTruthy()
  expect(screen.getByText(/Nothing above 16\.0 kHz/)).toBeTruthy()
  expect(screen.getByText(/20,700 tracks measured/)).toBeTruthy()
  expect(screen.queryByText('Radiohead · OKNOTOK')).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'Clipped (1)' }))
  expect(screen.getByText('Radiohead · OKNOTOK')).toBeTruthy()
  expect(screen.getByText(/2\.1% clipped/)).toBeTruthy()
  expect(screen.getByRole('link', { name: /OKNOTOK/ }).getAttribute('href')).toBe('/library/albums/201')
})

it('says so when nothing has been measured yet', async () => {
  found = { tracks: 0, lossy: [], clipped: [] }
  renderDialog()
  expect(await screen.findByText(/Nothing has been measured yet/)).toBeTruthy()
})
