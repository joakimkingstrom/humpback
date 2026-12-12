import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { CoverDialog } from './Covers'

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let answer: Record<string, unknown>
let sent: [string, unknown][]
const song = {
  rating_key: 3200,
  title: 'Glory Box',
  artist: 'Isaac Hayes',
  artist_rating_key: 120,
  album_rating_key: 220,
  album_title: 'Hot Buttered Soul',
  album_thumb: null,
  year: 1969,
  original: false,
}

beforeEach(() => {
  sent = []
  answer = { title: 'Glory Box (Live)', songs: [song], can_choose: true, status: 'unknown', by_hand: false }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      if (input.method !== 'GET') sent.push([input.method, input.method === 'PUT' ? await input.json() : null])
      return json(answer)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <CoverDialog libraryId={1} trackKey={3201} onClose={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>,
  )

it('lets an admin mark any track as a cover of one of its title, or all the same, or not one', async () => {
  show()
  expect(await screen.findByRole('heading', { name: 'Mark as a cover' })).toBeTruthy()
  expect(screen.getByText(/Cover songs don’t know/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'This is the original' }))
  await waitFor(() => expect(sent.at(-1)).toEqual(['PUT', { rating_key: 3200, cover: true }]))
  fireEvent.click(screen.getByRole('button', { name: 'A cover, of none of these' }))
  await waitFor(() => expect(sent.at(-1)).toEqual(['PUT', { rating_key: null, cover: true }]))
  fireEvent.click(screen.getByRole('button', { name: 'Not a cover' }))
  await waitFor(() => expect(sent.at(-1)).toEqual(['PUT', { rating_key: null, cover: false }]))
})

it('forgets what was marked by hand', async () => {
  answer = { ...answer, status: 'original', by_hand: true }
  show()
  expect(await screen.findByText('Marked by hand.')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Not a cover' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: /Forget it/ }))
  await waitFor(() => expect(sent.at(-1)).toEqual(['DELETE', null]))
})
