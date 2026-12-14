import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ServiceUse } from './ServiceUse'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('says how much a service was asked in the last 30 days, and when last', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () =>
        new Response(
          JSON.stringify([
            { service: 'fanart', requests: 1234, bytes: 52_000_000, last_at: new Date(Date.now() - 5 * 60_000).toISOString() },
          ]),
          { headers: { 'content-type': 'application/json' } },
        ),
    ),
  )
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ServiceUse service="fanart" />
      <ServiceUse service="tidal" />
    </QueryClientProvider>,
  )
  expect(await screen.findByText(/^Last 30 days: 1,234 requests · 52 MB back · last request 5 minutes ago$/)).toBeInTheDocument()
  expect(screen.getByText('Not asked in the last 30 days')).toBeInTheDocument()
})
