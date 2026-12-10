import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { FontsCard } from './FontsCard'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let preferences: Record<string, unknown>
let saved: Record<string, unknown>[]
const account = () => ({ id: 1, username: 'me', is_admin: false, plex: true, preferences })

beforeEach(() => {
  preferences = { fonts: { heading: null, display: 'Anton', text: null } }
  saved = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/auth/me/preferences') {
        preferences = await input.json()
        saved.push(preferences.fonts as Record<string, unknown>)
        return json(account())
      }
      if (url.pathname === '/api/auth/me') return json(account())
      if (url.pathname === '/api/artwork/fonts') return json([{ name: 'Display', fonts: ['Anton', 'Playfair Display'] }])
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <FontsCard />
      </MemoryRouter>
    </QueryClientProvider>,
  )

it('picks a font for each kind of text from those offered, and goes back to Humpback’s own', async () => {
  show()
  // Headings first: none chosen, so Humpback's own is the one that's on.
  fireEvent.click(await screen.findByRole('button', { name: 'Playfair Display' }))
  await waitFor(() => expect(saved).toEqual([{ heading: 'Playfair Display', display: 'Anton', text: null }]))
  expect(await screen.findByText('Now: Playfair Display')).toBeTruthy()

  // Names and numbers have one already: back to Humpback's own.
  fireEvent.click(screen.getByRole('button', { name: 'Names and numbers' }))
  expect(screen.getByText('Now: Anton')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /Humpback’s own \(Bricolage Grotesque\)/ }))
  await waitFor(() => expect(saved[1]).toEqual({ heading: 'Playfair Display', display: null, text: null }))
  // (Which fonts are offered is an admin's: no link for anyone else.)
  expect(screen.queryByRole('link', { name: 'Text logo fonts' })).toBeNull()
})
