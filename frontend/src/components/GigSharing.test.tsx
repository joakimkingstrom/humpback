import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import type { LiveShow } from '../api/live'
import { GigRow } from './GigRow'
import { GigSharingCard } from './GigSharingCard'
import { SharedGigsCard } from './SharedGigsCard'

const json = (body: unknown, status = 200) =>
  new Response(body === null ? null : JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const gig: LiveShow = {
  id: 7,
  ids: [7],
  source: 'own',
  sources: ['own'],
  starred: false,
  got_ticket: false,
  is_new: false,
  hidden: false,
  tickets: [],
  name: 'Radiohead, The Support',
  festival: false,
  start_date: '2027-03-04',
  start_time: '20:00',
  end_date: null,
  status: 'scheduled',
  venue: 'Debaser',
  city: 'Stockholm',
  region: null,
  country: 'SE',
  distance_km: 2,
  ticket_url: null,
  seller: null,
  page_url: null,
  artists: [{ name: 'Radiohead', headliner: true, library_id: 1, item_key: 100 }],
  performers: [
    { name: 'Radiohead', headliner: true },
    { name: 'The Support', headliner: false },
  ],
  own: true,
  can_share: true,
  shared: false,
  shared_choice: null,
  latitude: 59.317,
  longitude: 18.074,
}

const sharing = () => ({
  server_on: true,
  network_on: true,
  friends_on: false,
  from_network: true,
  sources: [
    { source: 'own', may_share: true, caution: false, why: 'Gigs you added yourself.', shared: false, gigs: 2 },
    { source: 'calendar', may_share: true, caution: false, why: 'Gigs from your calendar links.', shared: false, gigs: 0 },
    {
      source: 'jambase',
      may_share: true,
      caution: true,
      why: 'Gigs found by JamBase. Its terms don’t allow passing listings on.',
      shared: false,
      gigs: 5,
    },
    { source: 'ticketmaster', may_share: true, caution: true, why: 'Gigs found by Ticketmaster.', shared: false, gigs: 0 },
    { source: 'network', may_share: false, caution: false, why: 'Not passed on.', shared: false, gigs: 1 },
  ],
})

function serve(page: React.ReactNode, state = sharing()) {
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' || input.method === 'DELETE' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/live/sharing') {
        state.from_network = body.from_network
        for (const source of state.sources) source.shared = body.sources.includes(source.source)
      }
      if (call.endsWith('/api/live/sharing')) return json(state)
      if (call === 'GET /api/live/places') return json([{ name: 'Stockholm, Sweden', latitude: 59.33, longitude: 18.07, country: 'SE' }])
      if (call === 'POST /api/live/shows') return json(gig, 201)
      if (call.endsWith('/api/federation/open'))
        return json({ on: true, can: true, known: 3, servers: [], agreed: 0, established: 0, trial: false, mb_a_day: 100, used_mb: 0 })
      if (call.endsWith('/api/federation/gigs'))
        return json({ on: body?.on ?? true, given: 3, people: 1, servers: 2, held: 14, waiting: 1 })
      return json(null, 204)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{page}</MemoryRouter>
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  localStorage.clear()
  vi.unstubAllGlobals()
})

/** The card opened, as a click on its title does. */
async function open() {
  fireEvent.click(await screen.findByRole('button', { name: 'Your gigs and sharing' }))
}

it('is folded until opened, with Add a gig there all the same', async () => {
  serve(<GigSharingCard />)
  expect(await screen.findByRole('button', { name: 'Add a gig' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Your gigs and sharing' }).getAttribute('aria-expanded')).toBe('false')
  expect(screen.queryByRole('switch')).toBeNull()
  await open()
  expect(await screen.findByRole('switch', { name: 'Gigs you add yourself' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Add a gig' })).toBeTruthy()
})

it('lets each person choose which sources’ gigs they share, whatever found them', async () => {
  const calls = serve(<GigSharingCard />)
  await open()
  const own = await screen.findByRole('switch', { name: 'Gigs you add yourself' })
  expect(own.getAttribute('aria-checked')).toBe('false')
  expect(screen.getByRole('switch', { name: 'Gigs from your calendar links' })).toBeTruthy()
  // A gig service that has found them something can be shared too, its terms said beside it;
  // one that hasn't, and what other servers shared, have no switch.
  const jambase = screen.getByRole('switch', { name: 'Gigs from JamBase' })
  expect(screen.getByText(/Its terms don’t allow passing listings on\. 5 upcoming\./)).toBeTruthy()
  expect(screen.queryByRole('switch', { name: 'Gigs from Ticketmaster' })).toBeNull()
  expect(screen.getAllByRole('switch')).toHaveLength(4)
  fireEvent.click(jambase)
  await waitFor(() =>
    expect(calls.find((c) => c.call === 'PUT /api/live/sharing')?.body).toEqual({ sources: ['jambase'], from_network: true }),
  )
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Gigs from JamBase' }).getAttribute('aria-checked')).toBe('true'))
  fireEvent.click(own)
  await waitFor(() =>
    expect(calls.filter((c) => c.call === 'PUT /api/live/sharing').at(-1)?.body).toEqual({
      sources: ['jambase', 'own'],
      from_network: true,
    }),
  )
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Gigs you add yourself' }).getAttribute('aria-checked')).toBe('true'))
  fireEvent.click(screen.getByRole('switch', { name: 'Show gigs other servers shared' }))
  await waitFor(() =>
    expect(calls.filter((c) => c.call === 'PUT /api/live/sharing').at(-1)?.body).toEqual({
      sources: ['own', 'jambase'],
      from_network: false,
    }),
  )
})

it('says when the admin has turned sharing off', async () => {
  serve(<GigSharingCard />, { ...sharing(), server_on: false })
  await open()
  expect(await screen.findByText(/admin has turned off gig sharing/)).toBeTruthy()
})

it('says where gigs go when the server is only paired', async () => {
  serve(<GigSharingCard />, { ...sharing(), network_on: false, friends_on: true })
  await open()
  expect(await screen.findByText(/gigs are only shared with paired servers/)).toBeTruthy()
  cleanup()
  serve(<GigSharingCard />, { ...sharing(), network_on: false, friends_on: false })
  expect(await screen.findByText(/no gigs are shared yet/)).toBeTruthy()
})

it('adds a gig: who, when, where, and whether it’s shared', async () => {
  const calls = serve(<GigSharingCard />)
  fireEvent.click(await screen.findByRole('button', { name: 'Add a gig' }))
  const dialog = within(await screen.findByRole('dialog'))
  const add = dialog.getByRole('button', { name: 'Add the gig' }) as HTMLButtonElement
  expect(add.disabled).toBe(true)
  fireEvent.change(dialog.getByLabelText('Who’s playing'), { target: { value: 'Radiohead, The Support' } })
  fireEvent.click(dialog.getByRole('button', { name: /^When/ }))
  const grid = await screen.findByRole('grid')
  fireEvent.keyDown(grid, { key: 'PageDown' }) // a month from today
  fireEvent.keyDown(grid, { key: 'Enter' })
  fireEvent.change(dialog.getByLabelText('Doors or start time, if known'), { target: { value: '20:00' } })
  fireEvent.change(dialog.getByLabelText('Venue'), { target: { value: 'Debaser' } })
  fireEvent.change(dialog.getByLabelText('Town or city'), { target: { value: 'Stockh' } })
  fireEvent.click(await dialog.findByRole('button', { name: 'Stockholm, Sweden' }))
  fireEvent.click(dialog.getByRole('switch', { name: 'Share with other servers' }))
  await waitFor(() => expect(add.disabled).toBe(false))
  fireEvent.click(add)
  await waitFor(() => expect(calls.some((c) => c.call === 'POST /api/live/shows')).toBe(true))
  const sent = calls.find((c) => c.call === 'POST /api/live/shows')?.body as Record<string, unknown>
  expect(sent.acts).toEqual([{ name: 'Radiohead' }, { name: 'The Support' }])
  expect(String(sent.start_date)).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  expect([sent.start_time, sent.venue, sent.city, sent.country, sent.latitude]).toEqual(['20:00', 'Debaser', 'Stockholm', 'SE', 59.33])
  // Shared, though the gigs they add aren't as a rule: this gig's own choice.
  expect(sent.shared).toBe(true)
})

it('shares one gig from its row, and only a gig that may be', async () => {
  const calls = serve(
    <ul>
      <GigRow show={gig} libraryId={1} />
      <GigRow
        show={{
          ...gig,
          id: 8,
          ids: [8],
          source: 'jambase',
          sources: ['jambase'],
          own: false,
          can_share: true,
          name: 'Listed',
          artists: [{ name: 'Portishead', headliner: true }],
        }}
        libraryId={1}
      />
      <GigRow
        show={{ ...gig, id: 9, ids: [9], source: 'network', sources: ['network'], own: false, can_share: false, name: 'From afar' }}
        libraryId={1}
      />
    </ul>,
  )
  const buttons = screen.getAllByRole('button', { name: /with other servers/ })
  expect(buttons).toHaveLength(2) // their own gig and the listed one; not another server's
  expect(screen.getByText('Added by you')).toBeTruthy()
  expect(screen.getByText('Shared by another server')).toBeTruthy()
  expect(screen.getAllByRole('button', { name: 'Change Radiohead' })).toHaveLength(1)
  fireEvent.click(buttons[0]!)
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/live/shared')?.body).toEqual({ ids: [7], shared: true }))
  // Removing asks first.
  fireEvent.click(screen.getByRole('button', { name: 'Remove Radiohead' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
  await waitFor(() => expect(calls.some((c) => c.call === 'DELETE /api/live/shows/7')).toBe(true))
})

it('shows the admin what goes out and comes in, with a switch over it', async () => {
  const calls = serve(<SharedGigsCard />)
  expect(await screen.findByText(/3 gigs are shared from here, chosen gig by gig by 1 person/)).toBeTruthy()
  expect(screen.getByText(/14 gigs from 2 trusted servers, and 1 more server’s not shown/)).toBeTruthy()
  fireEvent.click(screen.getByRole('switch', { name: 'Share gigs with other servers' }))
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/federation/gigs')?.body).toEqual({ on: false }))
})
