import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AboutSourcesCard } from './AboutSourcesCard'

let saved: { order: string[]; off: string[] }[] = []

beforeEach(() => {
  saved = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (input.method === 'PUT') {
        const body = await input.clone().json()
        saved.push(body)
        return json(body)
      }
      return json({ order: ['nfo', 'wikipedia', 'lastfm', 'critiquebrainz', 'discogs'], off: [], lastfm_key: false })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('moves a place earlier and switches one off', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AboutSourcesCard />
    </QueryClientProvider>,
  )
  expect(await screen.findByText(/No key is set, so this source isn’t used/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'The music folder: earlier' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Discogs: earlier' }))
  await waitFor(() => expect(saved[0]?.order).toEqual(['nfo', 'wikipedia', 'lastfm', 'discogs', 'critiquebrainz']))
  fireEvent.click(screen.getByRole('switch', { name: /Wikipedia/ }))
  await waitFor(() => expect(saved[1]?.off).toEqual(['wikipedia']))
})
