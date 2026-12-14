import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { helpOf } from '../test/help'
import { afterEach, expect, it, vi } from 'vitest'
import { OpenNetworkCard } from './OpenNetworkCard'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const other = {
  key_id: 'a'.repeat(32),
  name: 'Other',
  address: 'https://other.example',
  neighbour: true,
  last_reached_at: null,
  silent: 2,
  checked: 12,
  mismatches: 0,
  near: 2,
  standing: false,
  status: 'checking',
  stopped_at: null as string | null,
  blocked_at: null as string | null,
  problem: null as string | null,
  sees_us: 'standing' as string | null,
  sees_us_at: '2026-12-13T09:00:00Z' as string | null,
}
const liar = {
  ...other,
  key_id: 'b'.repeat(32),
  name: 'Liar',
  neighbour: false,
  checked: 9,
  mismatches: 3,
  near: 0,
  status: 'stopped',
  stopped_at: '2026-12-11T10:00:00Z',
  problem: '3 of the 9 answers checked weren’t what the source says.',
  sees_us: null,
  sees_us_at: null,
}

function serve(start: { on: boolean; can: boolean; through_echo?: boolean }, logo = false) {
  const state = {
    through_echo: false,
    echo: 'echo.humpback.network',
    echo_address: null as string | null,
    waiting: { addresses: [] as string[], problem: null as string | null },
    ...start,
    known: 0,
    servers: [] as (typeof other)[],
    agreed: 0,
    established: 0,
    trial: false,
    mb_a_day: 100,
    used_mb: 3.4,
    requests_a_day: 50000,
    used_requests: 1234,
    starting_list: { url: null as string | null, read_at: null as string | null, servers: 0, problem: null },
  }
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/federation/open') {
        if (body.on !== undefined) state.on = body.on
        if (body.through_echo !== undefined) state.through_echo = body.through_echo
        state.echo_address = state.on && state.through_echo ? `echo://echo.humpback.network/${'c'.repeat(32)}` : null
      }
      if (call === 'PUT /api/federation/open/budget') Object.assign(state, body)
      if (call === 'PUT /api/federation/open/starting-list')
        state.starting_list = { url: body.url || null, read_at: '2026-12-13T01:00:00Z', servers: 7, problem: null }
      if (call === `POST /api/federation/open/servers/${'a'.repeat(32)}/block`)
        state.servers = state.servers.map((s) =>
          s.name === 'Other' ? { ...s, status: 'blocked', blocked_at: '2026-12-13T01:00:00Z', stopped_at: '2026-12-13T01:00:00Z' } : s,
        )
      if (call === `DELETE /api/federation/open/servers/${'a'.repeat(32)}/block`)
        state.servers = state.servers.map((s) => (s.name === 'Other' ? other : s))
      if (call === 'DELETE /api/federation/open/servers') {
        state.servers = []
        state.known = 0
      }
      if (call === 'POST /api/federation/open/servers' && body.address.startsWith('echo://')) {
        state.waiting = { addresses: [body.address], problem: null }
      } else if (call === 'POST /api/federation/open/servers') {
        if (!body.address.startsWith('https://')) return json({ detail: 'A server of humpback.network has an https:// address.' }, 400)
        state.servers = [other, liar]
        state.known = 3
        state.agreed = 40
        state.established = 12
      }
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OpenNetworkCard logo={logo} />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('is off until it’s turned on, and says what taking part makes known', async () => {
  const calls = serve({ on: false, can: true })
  const part = await screen.findByRole('switch', { name: 'Take part in humpback.network' })
  expect(part).toHaveAttribute('aria-checked', 'false')
  expect(await helpOf('Take part in humpback.network')).toMatch(/makes this server’s address and name known/)
  expect(screen.queryByText('A server that takes part')).not.toBeInTheDocument()
  fireEvent.click(part)
  await waitFor(() => expect(part).toHaveAttribute('aria-checked', 'true'))
  expect(calls.find((c) => c.call === 'PUT /api/federation/open')?.body).toEqual({ on: true })
  expect(screen.getByText(/No servers known yet/)).toBeInTheDocument()

  // A way in: a server's address. What's wrong with one is said.
  fireEvent.change(screen.getByLabelText('A server that takes part'), { target: { value: 'http://other.example' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText(/has an https:\/\/ address/)).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('A server that takes part'), { target: { value: 'https://other.example' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText('Other')).toBeInTheDocument()
  expect(screen.getByText(/3 servers known, 1 of them asked in turn/)).toBeInTheDocument()
  expect(screen.getAllByText(/not reached yet · hasn’t answered 2 times/)).toHaveLength(2)
  expect(screen.getByText(/40 answers agreed on by three servers with standing, 12 of them established/)).toBeInTheDocument()
  // The day's budget for these servers.
  expect(screen.getByText(/3 so far today/)).toBeInTheDocument()
  expect(screen.getByLabelText('Megabytes a day given to humpback.network')).toBeInTheDocument()
  // How each one's answers have checked out, and one that was stopped for them.
  expect(
    screen.getByText('12 of its answers checked against the source: none wrong · 2 slightly off (a spelling, an accent)'),
  ).toBeInTheDocument()
  expect(screen.getByText('3 of its 9 answers checked against the source didn’t match')).toBeInTheDocument()
  // How the other sees this server, as it said when last met.
  expect(screen.getByText(/^It gives this server standing \(said /)).toBeInTheDocument()
  // Each with its status: how far this server trusts it.
  expect(screen.getByText('Being checked')).toBeInTheDocument()
  expect(screen.getByText('Stopped')).toBeInTheDocument()
  expect(screen.getByText(/weren’t what the source says\. Nothing more is asked of it/)).toBeInTheDocument()
  expect(screen.getByText(/1,234 so far today/)).toBeInTheDocument()

  // Blocked, asked about first, and unblocked.
  fireEvent.click(screen.getByRole('button', { name: 'Block Other' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Block it' }))
  expect(await screen.findByText('Blocked')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Unblock Other' }))
  await waitFor(() => expect(screen.queryByText('Blocked')).not.toBeInTheDocument())

  // A starting list to read from.
  fireEvent.change(screen.getByLabelText('Starting list'), { target: { value: 'https://example.org/servers.json' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText(/7 servers listed, read/)).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'PUT /api/federation/open/starting-list')?.body).toEqual({ url: 'https://example.org/servers.json' })

  // Turning it off keeps them, for turning it on again; forgetting is asked for, and asked about.
  fireEvent.click(part)
  expect(await screen.findByText(/3 servers remembered from when this was on/)).toBeInTheDocument()
  expect(calls.some((c) => c.call === 'DELETE /api/federation/open/servers')).toBe(false)
  fireEvent.click(screen.getByRole('button', { name: 'Forget them' }))
  expect(screen.getByText('Forget the 3 servers?')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('button', { name: 'Forget them' }).at(-1)!)
  await waitFor(() => expect(screen.queryByText(/remembered from when this was on/)).not.toBeInTheDocument())
  expect(calls.some((c) => c.call === 'DELETE /api/federation/open/servers')).toBe(true)
})

it('has the network’s logo beside it in Get started, a link to its site', async () => {
  serve({ on: false, can: true }, true)
  expect(await screen.findByRole('link', { name: 'Humpback network (humpback.network)' })).toHaveAttribute(
    'href',
    'https://humpback.network',
  )
})

it('can’t be turned on without an https address of the server’s own', async () => {
  serve({ on: false, can: false })
  expect(await screen.findByRole('switch', { name: 'Take part in humpback.network' })).toBeDisabled()
  expect(screen.getByText(/needs an https address for it/)).toBeInTheDocument()
})

it('is reached through the echo by its network key alone, if the admin likes', async () => {
  const calls = serve({ on: false, can: true, through_echo: true })
  const part = await screen.findByRole('switch', { name: 'Take part in humpback.network' })
  expect(await helpOf('Take part in humpback.network')).toMatch(/network key alone: never its address or name/)
  expect(await helpOf('Reached through the echo')).toMatch(/\(echo\.humpback\.network\)/)
  fireEvent.click(part)
  // Its echo address, for giving to another server's admin.
  expect(await screen.findByText(`echo://echo.humpback.network/${'c'.repeat(32)}`)).toBeInTheDocument()
  // An echo address given is looked up at the network container's next round.
  fireEvent.change(screen.getByLabelText('A server that takes part'), {
    target: { value: `echo://echo.humpback.network/${'d'.repeat(32)}` },
  })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText(/Looked up through the echo at the next round: echo:\/\//)).toBeInTheDocument()
  // Reached at its address instead.
  fireEvent.click(screen.getByRole('switch', { name: 'Reached through the echo' }))
  await waitFor(() => expect(screen.queryByText(/This server’s echo address/)).not.toBeInTheDocument())
  expect(calls.filter((c) => c.call === 'PUT /api/federation/open').map((c) => c.body)).toEqual([{ on: true }, { through_echo: false }])
})

it('says what taking part through the echo needs', async () => {
  serve({ on: false, can: false, through_echo: true })
  expect(await screen.findByRole('switch', { name: 'Take part in humpback.network' })).toBeDisabled()
  expect(screen.getByText(/needs an echo to connect to \(ECHO_URL\)/)).toBeInTheDocument()
})
