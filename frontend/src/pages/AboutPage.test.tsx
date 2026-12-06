import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AboutPage } from './AboutPage'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let latest: unknown
beforeEach(() => {
  latest = {
    version: '0.2.40',
    url: 'https://github.com/x/releases/tag/v0.2.40',
    published_at: '2026-12-01T01:14:34Z',
    newer: true,
    checked_at: '2026-12-02T10:00:00Z',
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/about')
        return json({
          version: '0.2.31',
          channel: 'release',
          commit: 'abcdef0123',
          source_url: 'https://github.com/joakimkingstrom/plekstender',
          releases_url: 'https://github.com/joakimkingstrom/plekstender/releases',
        })
      if (path === '/api/about/latest') return json(latest)
      return json({}, 404)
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
      <AboutPage />
    </QueryClientProvider>,
  )

it('shows the version, the release notes, and checks for a newer one', async () => {
  show()
  expect(await screen.findByText('0.2.31')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Release notes' })).toHaveAttribute(
    'href',
    'https://github.com/joakimkingstrom/plekstender/releases',
  )
  expect(screen.getByRole('link', { name: 'abcdef0' })).toHaveAttribute(
    'href',
    'https://github.com/joakimkingstrom/plekstender/commit/abcdef0123',
  )
  fireEvent.click(screen.getByRole('button', { name: 'Check for a newer version' }))
  expect(await screen.findByText('0.2.40')).toBeTruthy()
  expect(screen.getByRole('link', { name: "what's new" })).toHaveAttribute('href', 'https://github.com/x/releases/tag/v0.2.40')
})

it('says so when this is the newest', async () => {
  latest = { version: '0.2.31', url: 'x', published_at: null, newer: false, checked_at: '2026-12-02T10:00:00Z' }
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Check for a newer version' }))
  expect(await screen.findByText('This is the newest release (0.2.31).')).toBeTruthy()
})
