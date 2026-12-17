import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { ArrivalsCard } from './ArrivalsCard'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const played = {
  album_key: 7,
  artist: 'Radiohead',
  title: 'OK Computer',
  folder: 'music (/music)',
  files: 12,
  note: 'It’s been played or rated, so its tags weren’t changed.',
  release_id: '0b6b4ba0-d36f-47bd-b4ea-6a5b91842d29',
  source: 'lidarr',
  found_at: new Date().toISOString(),
  ids: [1, 2],
}

function serve(folders: number) {
  let check = [played]
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      calls.push(`${input.method} ${url.pathname}`)
      if (input.method === 'POST') {
        const { ids } = (await input.json()) as { ids: number[] }
        calls.push(`checked ${ids.join(',')}`)
        check = []
        return new Response(null, { status: 204 })
      }
      return json({ folders, waiting: 3, tagged: 40, check })
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ArrivalsCard libraryId={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('lists the arrivals to check and marks them checked', async () => {
  const calls = serve(1)
  expect(await screen.findByText('New arrivals to check (1)')).toBeInTheDocument()
  expect(screen.getByText('40 files tagged by themselves in the last 30 days · 3 waiting.')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Radiohead · OK Computer' })).toHaveAttribute('href', '/library/albums/7')
  expect(screen.getByText(/^12 files in music \(\/music\)/)).toBeInTheDocument()
  expect(screen.getByText(played.note)).toBeInTheDocument()
  expect(screen.getByText(/Lidarr’s release/)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'on MusicBrainz' })).toHaveAttribute(
    'href',
    `https://musicbrainz.org/release/${played.release_id}`,
  )

  fireEvent.click(screen.getByRole('button', { name: 'Mark as checked: OK Computer' }))
  expect(await screen.findByText('Nothing to check.')).toBeInTheDocument()
  expect(screen.getByText('New arrivals')).toBeInTheDocument()
  expect(calls).toContain('POST /api/libraries/1/files/arrivals/checked')
  expect(calls).toContain('checked 1,2')
})

it('stays hidden while no folder tags its arrivals', async () => {
  const calls = serve(0)
  await vi.waitFor(() => expect(calls).toEqual(['GET /api/libraries/1/files/arrivals']))
  expect(screen.queryByText(/New arrivals/)).toBeNull()
})
