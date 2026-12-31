import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { InvitePage } from './InvitePage'
import { LoginPage } from './LoginPage'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function page(path: string, answer: (path: string, request: Request) => Response | Promise<Response>) {
  const requests: Request[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      requests.push(input.clone())
      return answer(new URL(input.url).pathname, input)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/invite/:token" element={<InvitePage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<p>Home</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return requests
}

describe('InvitePage', () => {
  it('makes an account from an invite link', async () => {
    const requests = page('/invite/abc', (path) => {
      if (path === '/api/auth/invite/abc') return json({ kind: 'account', username: null })
      if (path === '/api/auth/invite/abc/account') return json({ id: 2, username: 'kim', is_admin: false })
      return json({ detail: 'Not signed in' }, 401)
    })
    const button = await screen.findByRole('button', { name: 'Create my account' })
    expect(button).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'kim' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'too short' } })
    expect(button).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'correct horse battery' } })
    fireEvent.click(button)
    expect(await screen.findByText('Home')).toBeInTheDocument()
    const sent = requests.find((r) => new URL(r.url).pathname === '/api/auth/invite/abc/account')!
    expect(await sent.json()).toEqual({ username: 'kim', password: 'correct horse battery' })
  })

  it('sets a new password from a reset link, and says when a link has run out', async () => {
    const requests = page('/invite/xyz', (path) => {
      if (path === '/api/auth/invite/xyz') return json({ kind: 'reset', username: 'kim' })
      if (path === '/api/auth/invite/xyz/password') return json({ id: 2, username: 'kim', is_admin: false })
      return json({ detail: 'Not signed in' }, 401)
    })
    expect(await screen.findByText(/Choose a new password for kim/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Name')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'a brand new one' } })
    fireEvent.click(screen.getByRole('button', { name: 'Set password and sign in' }))
    await waitFor(() => expect(requests.some((r) => new URL(r.url).pathname === '/api/auth/invite/xyz/password')).toBe(true))

    cleanup()
    page('/invite/old', () => json({ detail: 'This link has been used or has expired' }, 404))
    expect(await screen.findByText(/has been used or has expired/)).toBeInTheDocument()
  })
})

describe('LoginPage, with a name and a password', () => {
  it('signs in', async () => {
    const requests = page('/login', (path) => {
      if (path === '/api/auth/setup') return json({ claimed: true })
      if (path === '/api/auth/login') return json({ detail: 'That name and password don’t match' }, 401)
      return json({ detail: 'Not signed in' }, 401)
    })
    const button = await screen.findByRole('button', { name: 'Sign in' })
    expect(button).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'kim' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'nope' } })
    fireEvent.click(button)
    expect(await screen.findByText('That name and password don’t match')).toBeInTheDocument()
    const sent = requests.find((r) => new URL(r.url).pathname === '/api/auth/login')!
    expect(await sent.json()).toEqual({ username: 'kim', password: 'nope' })
  })

  it('makes the admin account on a new instance, with the setup code', async () => {
    const requests = page('/login', (path) => {
      if (path === '/api/auth/setup') return json({ claimed: false })
      if (path === '/api/auth/setup/account') return json({ id: 1, username: 'roadie', is_admin: true })
      return json({ detail: 'Not signed in' }, 401)
    })
    const button = await screen.findByRole('button', { name: 'Create the admin account' })
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'roadie' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'correct horse battery' } })
    expect(button).toBeDisabled() // (no setup code yet)
    fireEvent.change(screen.getByLabelText('Setup code'), { target: { value: 'k7qf-2mxa-9wrt' } })
    fireEvent.click(button)
    await waitFor(() => expect(requests.some((r) => new URL(r.url).pathname === '/api/auth/setup/account')).toBe(true))
    const sent = requests.find((r) => new URL(r.url).pathname === '/api/auth/setup/account')!
    expect(await sent.json()).toEqual({ username: 'roadie', password: 'correct horse battery', setup_code: 'k7qf-2mxa-9wrt' })
  })
})
