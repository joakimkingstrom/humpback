import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { TailscalePage } from './TailscalePage'

const base = {
  available: true,
  state: 'Running',
  url: 'https://plekstender.example.ts.net',
  login_url: null,
  https: true,
  funnel_allowed: false,
  serve: true,
  funnel: false,
  error: null,
}
const fetchMock = vi.fn()

function renderWith(status: Record<string, unknown>) {
  let current: Record<string, unknown> = { ...base, ...status }
  fetchMock.mockImplementation(async (input: Request) => {
    if (input.method === 'PUT') current = { ...current, ...(await input.clone().json()) }
    const action = new URL(input.url).pathname.match(/\/tailscale\/(.+)$/)?.[1]
    if (action === 'disconnect') current = { ...current, state: 'Stopped', disconnected: true }
    if (action === 'connect') current = { ...current, state: 'Running', disconnected: false }
    if (action === 'sign-out')
      current = { ...current, state: 'NeedsLogin', url: null, login_url: 'https://login.tailscale.com/a/y', disconnected: false }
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

const posted = () =>
  fetchMock.mock.calls
    .map(([r]) => r as Request)
    .filter((r) => r.method === 'POST')
    .map((r) => new URL(r.url).pathname)

it('disconnects and connects again, still signed in', async () => {
  renderWith({ disconnected: false })
  fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))
  expect(await screen.findByRole('button', { name: 'Connect' })).toBeInTheDocument()
  expect(screen.getByText('Disconnected')).toBeInTheDocument()
  expect(screen.getByText(/Connect puts it back without signing in again/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
  expect(await screen.findByRole('button', { name: 'Disconnect' })).toBeInTheDocument()
  expect(posted()).toEqual(['/api/admin/tailscale/disconnect', '/api/admin/tailscale/connect'])
})

it('removes Plekstender from the tailnet, once asked, and says where to delete it', async () => {
  renderWith({ disconnected: false })
  fireEvent.click(await screen.findByRole('button', { name: 'Remove from your tailnet' }))
  const dialog = screen.getByRole('dialog')
  expect(within(dialog).getByRole('link', { name: 'Machines page' })).toHaveAttribute('href', 'https://login.tailscale.com/admin/machines')
  expect(posted()).toEqual([])
  fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
  // Signed out: the way to sign in again, and no more connection buttons.
  expect(await screen.findByRole('link', { name: 'sign in with Tailscale' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Disconnect|Remove from/ })).toBeNull()
  expect(posted()).toEqual(['/api/admin/tailscale/sign-out'])
})

it('asks again by itself while Tailscale isn’t answering (its container restarting)', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  renderWith({ available: false, state: null, url: null })
  expect(await screen.findByText('Tailscale isn’t running')).toBeInTheDocument()
  const asked = fetchMock.mock.calls.length
  await vi.advanceTimersByTimeAsync(5500)
  expect(fetchMock.mock.calls.length).toBeGreaterThan(asked)
  vi.useRealTimers()
})
