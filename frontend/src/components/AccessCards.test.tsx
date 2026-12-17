import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { AccessSettingsCard, LinkedSignInsCard, OidcSettingsCard, SignInProviders } from './AccessCards'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
const wrap = (node: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>
)

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('links the Access sign-in this page came through, and unlinks it', async () => {
  const linked = {
    id: 3,
    kind: 'access',
    issuer: 'https://myteam.cloudflareaccess.com',
    email: 'sam@example.com',
    created_at: '2026-12-14T10:00:00Z',
    last_used_at: null,
  }
  let state: { linked: (typeof linked)[]; access: string | null } = { linked: [], access: 'sam@example.com' }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      if (input.method === 'POST') state = { linked: [linked], access: null }
      if (input.method === 'DELETE') state = { linked: [], access: 'sam@example.com' }
      return json(state)
    }),
  )
  render(wrap(<LinkedSignInsCard />))
  expect(await screen.findByText(/came through Cloudflare Access as/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Link to this account' }))
  expect(await screen.findByText(/not used yet/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Unlink' }))
  expect(await screen.findByRole('button', { name: 'Link to this account' })).toBeInTheDocument()
})

it('shows nothing to someone with nothing linked who didn’t come through Access', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => json({ linked: [], access: null })),
  )
  const { container } = render(wrap(<LinkedSignInsCard />))
  await new Promise((r) => setTimeout(r, 20))
  expect(container).toBeEmptyDOMElement()
})

it('sets up Cloudflare Access, and says whether this page came through it', async () => {
  let state = { team: null as string | null, aud: null as string | null, from_env: false, here: null as string | null }
  const bodies: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      if (input.method === 'PUT') {
        const body = await input.json()
        bodies.push(body)
        state = body.team
          ? { team: 'https://myteam.cloudflareaccess.com', aud: body.aud, from_env: false, here: 'sam@example.com' }
          : { ...state, team: null, aud: null, here: null }
      }
      return json(state)
    }),
  )
  render(wrap(<AccessSettingsCard />))
  fireEvent.change(await screen.findByLabelText('Team domain'), { target: { value: 'myteam' } })
  fireEvent.change(screen.getByLabelText('Audience tag'), { target: { value: 'abc123' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText(/came through Access as sam@example.com/)).toBeInTheDocument()
  expect(bodies[0]).toEqual({ team: 'myteam', aud: 'abc123' })
  // Set up: folded, with an Edit button.
  expect(screen.getByText(/Set up for/)).toBeInTheDocument()
  expect(screen.queryByLabelText('Team domain')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
  fireEvent.click(screen.getByRole('button', { name: 'Turn off' }))
  await waitFor(() => expect(screen.getByLabelText('Team domain')).toHaveValue(''))
  expect(bodies[1]).toEqual({ team: null, aud: null })
})

it('links the sign-in provider set up here, from the Account page', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => json({ linked: [], access: null, oidc: 'Authentik' })),
  )
  render(wrap(<LinkedSignInsCard />))
  expect(await screen.findByRole('link', { name: 'Link Authentik' })).toHaveAttribute('href', '/api/auth/oidc/start?link=true')
})

it('sets up the sign-in provider, keeping the secret unless a new one is entered', async () => {
  let state = {
    issuer: null as string | null,
    client_id: null as string | null,
    has_secret: false,
    name: null as string | null,
    auto: false,
    from_env: false,
    redirect_uri: 'https://music.example.com/api/auth/oidc/callback',
  }
  const bodies: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      if (input.method === 'PUT') {
        const body = await input.json()
        bodies.push(body)
        state = { ...state, issuer: body.issuer, client_id: body.client_id, name: body.name, auto: body.auto, has_secret: true }
      }
      return json(state)
    }),
  )
  render(wrap(<OidcSettingsCard />))
  expect(await screen.findByText('https://music.example.com/api/auth/oidc/callback')).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('Name on the button'), { target: { value: 'Authentik' } })
  fireEvent.change(screen.getByLabelText('Issuer'), { target: { value: 'https://auth.example.com/application/o/humpback/' } })
  fireEvent.change(screen.getByLabelText('Client ID'), { target: { value: 'humpback' } })
  fireEvent.change(screen.getByLabelText('Client secret'), { target: { value: 's3cret' } })
  // Straight to the provider from the sign-in page.
  fireEvent.click(screen.getByRole('switch', { name: 'Send people straight to Authentik' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() =>
    expect(bodies).toEqual([
      {
        issuer: 'https://auth.example.com/application/o/humpback/',
        client_id: 'humpback',
        client_secret: 's3cret',
        name: 'Authentik',
        auto: true,
      },
    ]),
  )
  expect(await screen.findByText(/Set up with/)).toBeInTheDocument()
  expect(screen.getByText(/The sign-in page sends people straight to it/)).toBeInTheDocument()
  expect(screen.queryByLabelText('Issuer')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
  expect(screen.getByPlaceholderText('Kept: leave empty to keep it')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Turn off' }))
  await waitFor(() => expect(bodies.at(-1)).toEqual({ issuer: null, auto: false }))
})

it('has Cloudflare Access, and a provider only once one is added', async () => {
  const oidc = { issuer: null, client_id: null, has_secret: false, name: null, from_env: false, redirect_uri: 'https://m.example.com/cb' }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) =>
      json(new URL(input.url).pathname.includes('/oidc/') ? oidc : { team: null, aud: null, from_env: false, here: null }),
    ),
  )
  render(wrap(<SignInProviders />))
  const add = (await screen.findByRole('heading', { name: 'Add new OIDC provider' })).closest('section')!
  expect(screen.getByRole('heading', { name: 'Cloudflare Access' })).toBeInTheDocument()
  expect(screen.queryByLabelText('Issuer')).toBeNull()
  fireEvent.click(within(add).getByRole('button', { name: 'Add Keycloak' }))
  // Its card, named, with what a Keycloak issuer looks like; one provider at a time.
  expect(await screen.findByRole('heading', { name: 'Keycloak' })).toBeInTheDocument()
  expect(screen.getByLabelText('Name on the button')).toHaveValue('Keycloak')
  expect(screen.getByLabelText('Issuer')).toHaveAttribute('placeholder', 'https://auth.example.com/realms/myrealm')
  expect(within(add).queryByRole('button')).toBeNull()
  expect(within(add).getByText(/one sign-in provider at a time/)).toBeInTheDocument()
})
