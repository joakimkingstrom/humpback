import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { LoginPage } from './LoginPage'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

function page(from?: string) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/auth/setup') return json({ claimed: true })
      if (path === '/api/auth/oidc') return json({ set_up: true, name: 'Authentik' })
      if (path === '/api/auth/access') return json({ set_up: false, email: null })
      return json({ detail: 'Not signed in' }, 401)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[{ pathname: '/login', state: from ? { from } : null }]}>
        <LoginPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('signs in with the provider set up here, back where the person was going', async () => {
  page('/library')
  expect(await screen.findByRole('link', { name: 'Sign in with Authentik' })).toHaveAttribute(
    'href',
    '/api/auth/oidc/start?after=%2Flibrary',
  )
  // The name and password are still there.
  expect(screen.getByLabelText('Name')).toBeInTheDocument()
})

it('says when the provider’s sign-in isn’t linked to anyone here', async () => {
  window.history.replaceState(null, '', '/login?oidc=unlinked')
  page()
  expect(await screen.findByText(/That Authentik sign-in isn’t linked to an account here/)).toBeInTheDocument()
})
