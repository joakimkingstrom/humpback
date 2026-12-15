import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { goToOidc } from '../api/accounts'
import { LoginPage } from './LoginPage'

// (Leaving the page for the provider: only noted.)
vi.mock('../api/accounts', async (original) => ({ ...(await original<typeof import('../api/accounts')>()), goToOidc: vi.fn() }))

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

function page(from?: string, { auto = false, search = '' } = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/auth/setup') return json({ claimed: true })
      if (path === '/api/auth/oidc') return json({ set_up: true, name: 'Authentik', auto })
      if (path === '/api/auth/access') return json({ set_up: false, email: null })
      return json({ detail: 'Not signed in' }, 401)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[{ pathname: '/login', search, state: from ? { from } : null }]}>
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

describe('set to send people straight to the provider', () => {
  beforeEach(() => vi.mocked(goToOidc).mockClear())

  it('goes there at once, with a way to sign in another way', async () => {
    page('/library', { auto: true })
    expect(await screen.findByText('Signing in with Authentik…')).toBeInTheDocument()
    await waitFor(() => expect(goToOidc).toHaveBeenCalledWith('/library'))
    expect(screen.getByRole('link', { name: 'Sign in another way' })).toHaveAttribute('href', '/login?local')
    expect(screen.queryByLabelText('Name')).toBeNull()
  })

  it('stays with ?local (signing out comes here), and when back from it with something to say', async () => {
    page('/library', { auto: true, search: '?local' })
    expect(await screen.findByRole('link', { name: 'Sign in with Authentik' })).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toBeInTheDocument()
    cleanup()
    page(undefined, { auto: true, search: '?oidc=failed' })
    expect(await screen.findByLabelText('Name')).toBeInTheDocument()
    expect(goToOidc).not.toHaveBeenCalled()
  })
})
