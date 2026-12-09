import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LoginPage } from './LoginPage'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function page() {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      requests.push(input.clone())
      const path = new URL(input.url).pathname
      if (path === '/api/auth/setup') return json({ claimed: true })
      if (path === '/api/auth/passkeys/login/options') return json({ challenge: 'abc', rpId: 'localhost' })
      if (path === '/api/auth/passkeys/login') return json({ id: 1, username: 'kim', is_admin: false })
      return json({ detail: 'Not signed in' }, 401)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/login']}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<p>Home</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return requests
}

describe('LoginPage, with a passkey', () => {
  it('isn’t offered where the browser can’t do passkeys', async () => {
    page()
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign in with a passkey' })).not.toBeInTheDocument()
  })

  it('signs in with what the browser’s prompt gives', async () => {
    vi.stubGlobal('PublicKeyCredential', {
      parseCreationOptionsFromJSON: (options: unknown) => options,
      parseRequestOptionsFromJSON: (options: unknown) => options,
    })
    const get = vi.fn(async () => ({ toJSON: () => ({ id: 'cred', response: {} }) }))
    vi.stubGlobal('navigator', { ...navigator, credentials: { get } })
    const requests = page()
    fireEvent.click(await screen.findByRole('button', { name: 'Sign in with a passkey' }))
    expect(await screen.findByText('Home')).toBeInTheDocument()
    expect(get).toHaveBeenCalledWith({ publicKey: { challenge: 'abc', rpId: 'localhost' } })
    const sent = requests.find((r) => new URL(r.url).pathname === '/api/auth/passkeys/login')!
    expect(await sent.json()).toEqual({ credential: { id: 'cred', response: {} } })
  })
})
