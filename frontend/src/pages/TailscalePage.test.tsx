import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { TailscalePage } from './TailscalePage'

const base = {
  available: true, state: 'Running', url: 'https://plekstender.example.ts.net', login_url: null, https: true,
  funnel_allowed: false, serve: true, funnel: false, error: null,
}
const fetchMock = vi.fn()

function renderWith(status: Record<string, unknown>) {
  let current = { ...base, ...status }
  fetchMock.mockImplementation(async (input: Request) => {
    if (input.method === 'PUT') current = { ...current, ...(await input.clone().json()) }
    return new Response(JSON.stringify(current), { headers: { 'content-type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <TailscalePage />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

it('says how to add Tailscale when its container is not there', async () => {
  renderWith({ available: false, state: null, url: null })
  expect(await screen.findByText('Tailscale isn’t running')).toBeInTheDocument()
  expect(screen.getByText('docker compose --profile tailscale up -d')).toBeInTheDocument()
})

it('links to signing the machine in', async () => {
  renderWith({ state: 'NeedsLogin', url: null, login_url: 'https://login.tailscale.com/a/x' })
  expect(await screen.findByRole('link', { name: 'sign in with Tailscale' })).toHaveAttribute('href', 'https://login.tailscale.com/a/x')
  expect(screen.getByText('Needs signing in')).toBeInTheDocument()
})

it('serves on the tailnet, and Funnel only once the tailnet allows it, with a warning', async () => {
  renderWith({})
  expect(await screen.findByRole('link', { name: 'https://plekstender.example.ts.net' })).toBeInTheDocument()
  const funnel = screen.getByRole('checkbox', { name: /Also on the internet/ })
  expect(funnel).toBeDisabled()
  cleanup()
  renderWith({ funnel_allowed: true })
  fireEvent.click(await screen.findByRole('checkbox', { name: /Also on the internet/ }))
  expect(await screen.findByText(/sign-in page is on the internet now/)).toBeInTheDocument()
  const [put] = fetchMock.mock.calls.map(([r]) => r as Request).filter((r) => r.method === 'PUT')
  expect(await put.clone().json()).toEqual({ serve: true, funnel: true })
})

it('says why Serve can’t work without an HTTPS certificate', async () => {
  renderWith({ https: false })
  expect(await screen.findByText(/Serve can’t work yet/)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Tailscale’s guide' })).toHaveAttribute('href', 'https://tailscale.com/kb/1153/enabling-https')
})
