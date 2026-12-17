import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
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

  it('offers passkeys in a browser, and says the desktop app can’t use them', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ detail: 'Not signed in' }), { status: 401 })),
    )
    vi.stubGlobal('PublicKeyCredential', { parseCreationOptionsFromJSON: vi.fn(), parseRequestOptionsFromJSON: vi.fn() })
    vi.stubGlobal('navigator', { ...navigator, credentials: {} })
    const page = () => (
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <LoginPage />
        </MemoryRouter>
      </QueryClientProvider>
    )
    const { unmount } = render(page())
    expect(await screen.findByRole('button', { name: 'Sign in with a passkey' })).toBeInTheDocument()
    expect(screen.queryByText(/not in the app/)).not.toBeInTheDocument()
    unmount()
    // In the desktop app (its bridge is there): no passkey button, which would never answer.
    ;(window as { humpback?: unknown }).humpback = { native: { version: 2 } }
    render(page())
    expect(await screen.findByText('Passkeys work in a browser, not in the app.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign in with a passkey' })).not.toBeInTheDocument()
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

  describe('in the desktop app, signing in from the browser (bridge 4)', () => {
    function app(answers: object[]) {
      const posted: unknown[] = []
      let me: unknown = null
      vi.stubGlobal(
        'fetch',
        vi.fn(async (input: Request) => {
          const path = new URL(input.url).pathname
          const json = (body: unknown, status = 200) =>
            new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
          if (path === '/api/auth/access') return json({ set_up: true })
          if (path === '/api/auth/oidc') return json({ set_up: true, name: 'Google', auto: true })
          if (path === '/api/auth/app-sign-in/redeem') {
            posted.push(await input.json())
            me = { id: 1, username: 'joakim', preferences: {} }
            return json(me)
          }
          if (path === '/api/auth/me' && me) return json(me)
          return json({ detail: 'Not signed in' }, 401)
        }),
      )
      const signInWithBrowser = vi.fn(async (): Promise<object | null> => answers.shift() ?? null)
      const cancelSignIn = vi.fn()
      ;(window as { humpback?: unknown }).humpback = {
        native: { version: 4, signInWithBrowser, cancelSignIn, accessSeen: async () => false },
      }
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
      return { posted, signInWithBrowser, cancelSignIn }
    }

    it('signs in with a passkey from the browser, and swaps the code for a session', async () => {
      let back: (answer: object | null) => void = () => undefined
      const { posted, signInWithBrowser } = app([])
      signInWithBrowser.mockImplementationOnce(() => new Promise((resolve) => (back = resolve)))
      // (Not straight off to the provider, as a browser would be: the choice is the person's.)
      fireEvent.click(await screen.findByRole('button', { name: 'Sign in with a passkey' }))
      expect(await screen.findByText('Sign in with your browser to continue.')).toBeInTheDocument()
      // Behind Cloudflare Access, the browser may ask for it too.
      expect(await screen.findByText('Cloudflare Access may ask you to sign in there first.')).toBeInTheDocument()
      back({ code: 'the-code', secret: 'the-secret' })
      expect(await screen.findByText('Home')).toBeInTheDocument()
      expect(posted).toEqual([{ code: 'the-code', secret: 'the-secret' }])
      expect(screen.queryByText('Passkeys work in a browser, not in the app.')).not.toBeInTheDocument()
    })

    it('offers the sign-in provider in the browser, and in the app as before', async () => {
      const { signInWithBrowser, cancelSignIn } = app([])
      let back: (answer: object | null) => void = () => undefined
      signInWithBrowser.mockImplementationOnce(() => new Promise((resolve) => (back = resolve)))
      expect(await screen.findByRole('link', { name: 'Sign in with Google in this window instead' })).toHaveAttribute(
        'href',
        '/api/auth/oidc/start',
      )
      fireEvent.click(screen.getByRole('button', { name: 'Sign in with Google in your browser' }))
      expect(await screen.findByRole('link', { name: 'Sign in with Google in this window instead' })).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
      expect(cancelSignIn).toHaveBeenCalledOnce()
      back(null)
      // Cancelled: back to the choices, with nothing to say.
      expect(await screen.findByRole('button', { name: 'Sign in with a passkey' })).toBeInTheDocument()
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })

    it('says what went wrong', async () => {
      app([{ problem: 'Your browser didn’t open. Try again.' }])
      fireEvent.click(await screen.findByRole('button', { name: 'Sign in with a passkey' }))
      expect(await screen.findByText('Your browser didn’t open. Try again.')).toBeInTheDocument()
    })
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
