import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { LoginPage } from './LoginPage'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('lets someone Cloudflare Access signed in continue without signing in again', async () => {
  let signedIn = false
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      calls.push(`${input.method} ${path}`)
      if (path === '/api/auth/setup') return json({ claimed: true })
      if (path === '/api/auth/access') return json({ set_up: true, email: 'sam@example.com' })
      if (path === '/api/auth/access/sign-in') {
        signedIn = true
        return new Response(null, { status: 204 })
      }
      if (path === '/api/auth/me' && signedIn) return json({ id: 1, username: 'sam', is_admin: false })
      return json({ detail: 'Not signed in' }, 401)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <LoginPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const continuing = await screen.findByRole('button', { name: 'Continue as sam@example.com' })
  // The name and password are still there, for signing in as someone else.
  expect(screen.getByLabelText('Name')).toBeInTheDocument()
  fireEvent.click(continuing)
  await waitFor(() => expect(calls).toContain('POST /api/auth/access/sign-in'))
  await waitFor(() => expect(calls.filter((c) => c === 'GET /api/auth/me').length).toBeGreaterThan(1))
})
