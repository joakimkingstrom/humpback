import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { HeardSoFar } from './HeardSoFar'

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({ heard: 35912, songs: 94498, share: 38, artists_heard: 812, artists: 1367, albums_heard: 4120, albums: 7790 }),
          { headers: { 'content-type': 'application/json' } },
        ),
    ),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it("shows how much of the library you've heard, and leads to what you haven't", async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <HeardSoFar libraryId={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByText('38%')).toBeTruthy()
  expect(screen.getByText(/35,912 of 94,498 tracks heard/)).toBeTruthy()
  expect(screen.getByRole('link').getAttribute('href')).toBe('/play/tracks?played=no')
  // The artists and albums too.
  expect(screen.getByText('Artists')).toBeTruthy()
  expect(screen.getByText('59%')).toBeTruthy()
  expect(screen.getByText('· 4,120 of 7,790')).toBeTruthy()
})
