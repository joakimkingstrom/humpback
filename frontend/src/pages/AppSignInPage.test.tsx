import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { appSignInRequest } from '../appSignIn'
import { AppSignInPage } from './AppSignInPage'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const CHALLENGE = 'lOTDQhUyOJd46iaj98Fn_xiJYJ1mbH82TlfQaukEbLc'
const LINK = `/app-sign-in?challenge=${CHALLENGE}&port=51234&state=abcdefghijklmnop`
const IPHONE_LINK = `/app-sign-in?challenge=${CHALLENGE}&app=iphone&state=abcdefghijklmnop`

function LoginSpy() {
  const location = useLocation()
  return <p>Sign in, then back to {(location.state as { from: string }).from}</p>
}

function show(signedIn: boolean, leave = vi.fn(), link = LINK, access: string | null = null) {
  const posted: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
      if (path === '/api/auth/me')
        return signedIn ? json({ id: 1, username: 'joakim', preferences: {} }) : json({ detail: 'Not signed in' }, 401)
      if (path === '/api/auth/app-sign-in' && input.method === 'POST') {
        posted.push(await input.json())
        return json({ code: 'the-code', access })
      }
      return json({ detail: 'Not found' }, 404)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[link]}>
        <Routes>
          <Route path="/app-sign-in" element={<AppSignInPage leave={leave} />} />
          <Route path="/login" element={<LoginSpy />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { leave, posted }
}

it('signs in first, and comes back', async () => {
  show(false)
  expect(await screen.findByText(`Sign in, then back to ${LINK}`)).toBeInTheDocument()
})

it('sends the code back to the app once the person says yes', async () => {
  const { leave, posted } = show(true)
  fireEvent.click(await screen.findByRole('button', { name: 'Continue as joakim' }))
  expect(await screen.findByText('You’re signed in to the app. You can close this tab.')).toBeInTheDocument()
  expect(posted).toEqual([{ challenge: CHALLENGE, access: false }])
  expect(leave).toHaveBeenCalledWith('http://127.0.0.1:51234/signed-in?code=the-code&state=abcdefghijklmnop')
})

it('sends nothing when the person says no', async () => {
  const { leave, posted } = show(true)
  fireEvent.click(await screen.findByRole('button', { name: 'Not now' }))
  expect(screen.getByText('The app isn’t signed in. You can close this tab.')).toBeInTheDocument()
  expect(posted).toEqual([])
  expect(leave).not.toHaveBeenCalled()
})

it('only takes what the app sends', () => {
  expect(appSignInRequest(`?challenge=${CHALLENGE}&port=51234&state=abcdefghijklmnop`)).toEqual({
    challenge: CHALLENGE,
    state: 'abcdefghijklmnop',
    app: 'desktop',
    back: 'http://127.0.0.1:51234/signed-in',
  })
  expect(appSignInRequest(`?challenge=${CHALLENGE}&app=iphone&state=abcdefghijklmnop`)).toEqual({
    challenge: CHALLENGE,
    state: 'abcdefghijklmnop',
    app: 'iphone',
    back: 'humpback://signed-in',
  })
  expect(appSignInRequest(`?challenge=${CHALLENGE}&app=iphone&port=51234&state=abcdefghijklmnop`)).toBeNull()
  expect(appSignInRequest(`?challenge=${CHALLENGE}&app=iphone&state=x`)).toBeNull()
  expect(appSignInRequest(`?challenge=${CHALLENGE}&port=80&state=abcdefghijklmnop`)).toBeNull()
  expect(appSignInRequest(`?challenge=${CHALLENGE}&port=51234.5&state=abcdefghijklmnop`)).toBeNull()
  expect(appSignInRequest(`?challenge=short&port=51234&state=abcdefghijklmnop`)).toBeNull()
  expect(appSignInRequest(`?challenge=${CHALLENGE}&port=51234&state=x`)).toBeNull()
  expect(appSignInRequest('')).toBeNull()
})

it('sends the iPhone app its code at its own address', async () => {
  const { leave, posted } = show(true, vi.fn(), IPHONE_LINK)
  expect(await screen.findByText('Sign in to the iPhone app?')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Continue as joakim' }))
  expect(await screen.findByText('You’re signed in to the app. You can close this tab.')).toBeInTheDocument()
  expect(posted).toEqual([{ challenge: CHALLENGE, access: true }])
  expect(leave).toHaveBeenCalledWith('humpback://signed-in?code=the-code&state=abcdefghijklmnop')
})

it('gives the iPhone app Cloudflare Access’s token too, behind Access', async () => {
  const { leave } = show(true, vi.fn(), IPHONE_LINK, 'the.access.token')
  fireEvent.click(await screen.findByRole('button', { name: 'Continue as joakim' }))
  expect(await screen.findByText('You’re signed in to the app. You can close this tab.')).toBeInTheDocument()
  expect(leave).toHaveBeenCalledWith('humpback://signed-in?code=the-code&state=abcdefghijklmnop&access=the.access.token')
})

it('closes the iPhone’s sheet with no code when the person says no', async () => {
  const { leave, posted } = show(true, vi.fn(), IPHONE_LINK)
  fireEvent.click(await screen.findByRole('button', { name: 'Not now' }))
  expect(posted).toEqual([])
  expect(leave).toHaveBeenCalledWith('humpback://signed-in?error=declined&state=abcdefghijklmnop')
})
