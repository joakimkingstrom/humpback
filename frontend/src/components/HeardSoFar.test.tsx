import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { HeardSoFar } from './HeardSoFar'

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ heard: 35912, songs: 94498, share: 38 }), { headers: { 'content-type': 'application/json' } })))
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it("shows how much of the library you've heard, and leads to what you haven't", async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <HeardSoFar serverId={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByText('38%')).toBeTruthy()
  expect(screen.getByText(/35,912 of 94,498 tracks heard/)).toBeTruthy()
  expect(screen.getByRole('link').getAttribute('href')).toBe('/play/tracks?played=no')
})
