import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { LyricsSourcesCard } from './LyricsSourcesCard'

let services: { id: string; configured: boolean; enabled: boolean }[]
let puts: { path: string; body: unknown }[]

beforeEach(() => {
  services = [
    { id: 'fanart', configured: true, enabled: true },
    { id: 'lrclib', configured: true, enabled: true },
    { id: 'listenbrainz', configured: true, enabled: true },
  ]
  puts = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (path === '/api/admin/services/use') return json([{ service: 'lrclib', requests: 1234, bytes: 10_000, last_at: null }])
      if (input.method === 'PUT') {
        const body = await input.json()
        puts.push({ path, body })
        services = services.map((s) => (path.endsWith(`/${s.id}`) ? { ...s, enabled: body.enabled } : s))
      }
      return json(services)
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('has LRCLIB on, with its requests, and turns it off', async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <LyricsSourcesCard />
    </QueryClientProvider>,
  )
  expect(screen.getByRole('heading', { name: 'Default sources' })).toBeInTheDocument()
  const on = await screen.findByRole('switch', { name: /LRCLIB/ })
  expect(on).toHaveAttribute('aria-checked', 'true')
  expect(await screen.findByText(/1,234/)).toBeInTheDocument()
  fireEvent.click(on)
  await waitFor(() => expect(puts).toEqual([{ path: '/api/admin/services/lrclib', body: { enabled: false } }]))
  await waitFor(() => expect(screen.getByRole('switch', { name: /LRCLIB/ })).toHaveAttribute('aria-checked', 'false'))
})

it('turns ListenBrainz off by itself', async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <LyricsSourcesCard />
    </QueryClientProvider>,
  )
  fireEvent.click(await screen.findByRole('switch', { name: /ListenBrainz/ }))
  await waitFor(() => expect(puts).toEqual([{ path: '/api/admin/services/listenbrainz', body: { enabled: false } }]))
  await waitFor(() => expect(screen.getByRole('switch', { name: /ListenBrainz/ })).toHaveAttribute('aria-checked', 'false'))
  expect(screen.getByRole('switch', { name: /LRCLIB/ })).toHaveAttribute('aria-checked', 'true')
})
