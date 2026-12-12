import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LoginCallbackPage, LoginPage } from './LoginPage'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  delete (window as { humpback?: unknown }).humpback
})

describe('LoginPage', () => {
  it('offers a name and a password when signed out, and no Plex sign-in', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ detail: 'Not signed in' }), { status: 401 })),
    )
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('button', { name: /sign in/i })).toBeInTheDocument()
    expect(screen.queryByText(/Plex/)).not.toBeInTheDocument()
  })

  it('asks a new instance for the setup code from the log', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request) => {
        const path = new URL(input.url).pathname
        const json = (body: unknown, status = 200) =>
          new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
        if (path === '/api/auth/setup') return json({ claimed: false })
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
    expect(await screen.findByLabelText('Setup code')).toBeInTheDocument()
    expect(screen.getByText(/docker compose logs frontend/)).toBeInTheDocument()
  })

  it('tells the browser to go back to the app', () => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/login/callback?in=app']}>
          <LoginCallbackPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(screen.getByText(/Go back to Humpback’s app/)).toBeInTheDocument()
    expect(fetch).not.toHaveBeenCalled()
  })
})
