import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { OtherServersPage, SharingPage } from './OtherServersPage'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const away = {
  id: 7,
  name: 'Away',
  address: 'https://away.example',
  key_id: 'a'.repeat(32),
  invited: true,
  requests_per_hour: 600,
  stream_mb_per_day: 2000,
  created_at: '2026-12-01T10:00:00Z',
  key_changed_at: null,
  last_heard_at: null,
  last_reached_at: null,
}

const analysis = {
  kind: 'analysis' as const,
  take: false,
  give: true,
  offered: 0,
  held: 0,
  taken_at: null,
  checked: 0,
  mismatches: 0,
  stopped_at: null as string | null,
  problem: null as string | null,
}

const anna = {
  id: 4,
  person: 'anna',
  what: 'library',
  created_at: '2026-12-09T10:00:00Z',
  bytes_today: 52_000_000,
  bytes_sent: 400_000_000,
  tracks_sent: 31,
  last_used_at: new Date().toISOString(),
}

function serve(reachable = true, hasLibrary = false, peer: object = away, open = true) {
  // (A paired server is closed at first; most tests start with it open.)
  if (open) localStorage.setItem('card-open:paired-7', '1')
  const state = { peers: [peer], invites: [] as unknown[] }
  let people = [anna]
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const { pathname } = new URL(input.url)
      const call = `${input.method} ${pathname}`
      const body = input.method === 'GET' || input.method === 'DELETE' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'POST /api/federation/invites') {
        state.invites.push({ id: 3, note: body.note, created_at: '2026-12-10T10:00:00Z', expires_at: '2026-12-17T10:00:00Z', link: null })
        return json({ ...(state.invites[0] as object), link: 'https://home.example/pair/tok.abc' }, 201)
      }
      if (call === 'POST /api/federation/pairings')
        return json({ detail: 'The server that answered has another key than the link names.' }, 422)
      if (call === 'POST /api/federation/pairings/7/hello') return json({ ok: true, detail: 'Away knows this server as Home.' })
      if (call === 'PATCH /api/federation/pairings/7') {
        if (body.shows_people != null) state.peers = [{ ...(state.peers[0] as object), shows_people: body.shows_people }]
        return json({ ...away, requests_per_hour: body.requests_per_hour })
      }
      if (call === 'GET /api/federation/pairings/7/people')
        return json(
          (peer as { listsPeople?: boolean | string[] }).listsPeople
            ? {
                listed: true,
                people: Array.isArray((peer as { listsPeople?: unknown }).listsPeople)
                  ? (peer as { listsPeople: string[] }).listsPeople
                  : ['anna', 'Bob', 'carl'],
              }
            : { listed: false, people: [] },
        )
      if (call === 'PUT /api/federation/pairings/7/exchange') {
        const kinds = (state.peers[0] as { exchange: { kind: string; held: number }[] }).exchange.map((was) => ({
          ...was,
          ...(body.take == null ? {} : { take: body.take, held: body.take ? was.held : 0 }),
          ...(body.give == null ? {} : { give: body.give }),
        }))
        state.peers = [{ ...(state.peers[0] as object), exchange: kinds }]
        return json(state.peers[0])
      }
      const changed = call.match(/^PUT \/api\/federation\/pairings\/7\/exchange\/(\w+)$/)
      if (changed) {
        const kinds = (state.peers[0] as { exchange: { kind: string }[] }).exchange.map((was) => {
          if (was.kind !== changed[1]) return was
          const now = { ...was, ...(body.take == null ? {} : { take: body.take }), ...(body.give == null ? {} : { give: body.give }) }
          if (body.take === true) Object.assign(now, { held: 1200, offered: 5000, checked: 40, mismatches: 1 })
          if (body.take === false) Object.assign(now, { held: 0 })
          return now
        })
        state.peers = [{ ...peer, exchange: kinds }]
        return json(state.peers[0])
      }
      if (call === 'GET /api/federation/census')
        return json({
          counted: true,
          servers: 2,
          paired: 1,
          waiting: 0,
          known: 2,
          versions: { '1.4.0': 2 },
          different: { tracks: 150000, albums: 12000, artists: 4000 },
          added_up: { tracks: 160000, albums: 13000, artists: 4500 },
          answers: 9000,
          mine: { tracks: 101199 },
        })
      if (call === 'GET /api/federation/map')
        return json({
          shared: true,
          world: 'f7db56be413ce4af',
          cells: 1024,
          tracks: 101020,
          albums: 7400,
          enough_here: true,
          servers: 1,
          paired: 1,
          waiting: 0,
          needed: 3,
          gaps: [],
        })
      if (call === 'GET /api/federation/pairings/7/grants') return json(people)
      if (call === 'POST /api/federation/pairings/7/grants') {
        if (body.person === 'toomany') return json({ detail: 'The library is already shared with 10 people, the most.' }, 409)
        people = [...people, { ...anna, id: 5, person: body.person, last_used_at: null as unknown as string }]
        return json(people[1], 201)
      }
      if (call === 'DELETE /api/federation/pairings/7/grants/4') {
        people = people.filter((p) => p.id !== 4)
        return new Response(null, { status: 204 })
      }
      if (call === 'DELETE /api/federation/pairings/7') {
        state.peers = []
        return new Response(null, { status: 204 })
      }
      return json({
        name: 'Home',
        address: reachable ? 'https://home.example' : 'http://home.lan',
        key_id: '0123456789abcdef'.repeat(2),
        reachable,
        shared_with: people.length,
        most_people: 10,
        has_library: hasLibrary,
        ...state,
      })
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OtherServersPage />
      <SharingPage />
    </QueryClientProvider>,
  )
  return calls
}

/** Each kind by itself: the table's switches are dimmed until Custom is chosen. */
async function custom() {
  fireEvent.click(await screen.findByRole('button', { name: 'Custom' }))
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

it('shows this server, makes a link once, and says why a link from elsewhere didn’t work', async () => {
  const calls = serve()
  expect(await screen.findByText('https://home.example')).toBeInTheDocument()
  expect(screen.getByText('0123 4567 89ab cdef 0123 4567 89ab cdef')).toBeInTheDocument()
  expect(screen.queryByText(/isn’t https/)).not.toBeInTheDocument()

  fireEvent.change(screen.getByLabelText('A link for (only you see this)'), { target: { value: 'Anna’s server' } })
  fireEvent.click(screen.getByRole('button', { name: 'Create link' }))
  expect(await screen.findByText('https://home.example/pair/tok.abc')).toBeInTheDocument()
  expect(await screen.findByText('Anna’s server')).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'POST /api/federation/invites')?.body).toEqual({ note: 'Anna’s server' })

  expect(screen.getByRole('button', { name: 'Pair' })).toBeDisabled()
  fireEvent.change(screen.getByLabelText('A link from another server'), { target: { value: ' https://away.example/pair/x.y ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Pair' }))
  expect(await screen.findByText(/another key than the link names/)).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'POST /api/federation/pairings')?.body).toEqual({ link: 'https://away.example/pair/x.y' })
})

it('checks, limits and ends a pairing', async () => {
  const calls = serve(false, false, away, false)
  expect(await screen.findByText('Away')).toBeInTheDocument()
  expect(screen.getByText('Used your link')).toBeInTheDocument()
  expect(screen.getByText(/isn’t https/)).toBeInTheDocument()
  // Closed at first: its name, address and buttons only, until its name opens it.
  const opener = screen.getByRole('button', { name: 'Away' })
  expect(opener).toHaveAttribute('aria-expanded', 'false')
  expect(screen.queryByLabelText('Requests per hour from Away')).not.toBeInTheDocument()
  fireEvent.click(opener)
  expect(opener).toHaveAttribute('aria-expanded', 'true')

  fireEvent.click(screen.getByRole('button', { name: 'Say hello' }))
  expect(await screen.findByText('Away knows this server as Home.')).toBeInTheDocument()

  // The limit's Save is there only once it's another number.
  expect(screen.queryByRole('button', { name: 'Save', hidden: false })).toBeDisabled() // (the name's, unchanged)
  fireEvent.change(screen.getByLabelText('Requests per hour from Away'), { target: { value: '60' } })
  const saves = screen.getAllByRole('button', { name: 'Save' })
  fireEvent.click(saves[saves.length - 1])
  await waitFor(() =>
    expect(calls.find((c) => c.call === 'PATCH /api/federation/pairings/7')?.body).toEqual({
      requests_per_hour: 60,
      stream_mb_per_day: null,
      shows_people: null,
    }),
  )

  // Ending asks first, in the app's own dialog.
  fireEvent.click(screen.getByRole('button', { name: 'End pairing' }))
  const dialog = await screen.findByRole('dialog', { name: 'End the pairing with Away?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'End the pairing' }))
  expect(await screen.findByText('None yet.')).toBeInTheDocument()
  expect(calls.some((c) => c.call === 'DELETE /api/federation/pairings/7')).toBe(true)
})

it('shares the library with a named person at a paired server, and stops', async () => {
  const calls = serve(true, true)
  // Who it's for, said plainly; who has it, and what they've played.
  expect(await screen.findByText(/for people you know/)).toBeInTheDocument()
  expect(await screen.findByText('anna')).toBeInTheDocument()
  expect(screen.getByText(/52 MB today · 31 tracks in all/)).toBeInTheDocument()

  const who = screen.getByLabelText('Someone at Away to share with')
  expect(screen.getByRole('button', { name: 'Share' })).toBeDisabled()
  fireEvent.change(who, { target: { value: 'bo@away' } }) // (a name, not an address)
  expect(screen.getByRole('button', { name: 'Share' })).toBeDisabled()
  fireEvent.change(who, { target: { value: ' bo ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Share' }))
  expect(await screen.findByText('bo')).toBeInTheDocument()
  expect(screen.getByText('Hasn’t played anything yet')).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'POST /api/federation/pairings/7/grants')?.body).toEqual({ person: 'bo' })

  // The most it can be shared with is the server's to say.
  fireEvent.change(who, { target: { value: 'toomany' } })
  fireEvent.click(screen.getByRole('button', { name: 'Share' }))
  expect(await screen.findByText(/already shared with 10 people/)).toBeInTheDocument()

  // What each may play in a day.
  fireEvent.change(screen.getByLabelText('Megabytes a day for each person at Away'), { target: { value: '500' } })
  const saves = screen.getAllByRole('button', { name: 'Save' })
  fireEvent.click(saves[saves.length - 1])
  await waitFor(() =>
    expect(calls.find((c) => c.call === 'PATCH /api/federation/pairings/7')?.body).toEqual({
      requests_per_hour: null,
      stream_mb_per_day: 500,
      shows_people: null,
    }),
  )

  // Stopping asks first.
  fireEvent.click(screen.getAllByRole('button', { name: 'Stop sharing' })[0])
  const dialog = await screen.findByRole('dialog', { name: 'Stop sharing with anna?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Stop sharing' }))
  await waitFor(() => expect(screen.queryByText('anna')).not.toBeInTheDocument())
})

it('takes a paired server’s analysis, gives it ours, and asks before taking it out', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis] })
  await custom()
  const take = await screen.findByRole('switch', { name: 'Request Away’s analysis' })
  const give = screen.getByRole('switch', { name: 'Share your analysis' })
  expect(take).toHaveAttribute('aria-checked', 'false')
  expect(give).toHaveAttribute('aria-checked', 'true')

  fireEvent.click(take)
  expect(await screen.findByText(/1,200 tracks use Away’s analysis · 40 checked/)).toBeInTheDocument()
  expect(screen.getByText('5,000 recordings')).toBeInTheDocument() // (on offer: what its summary said)
  expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange/analysis')?.body).toEqual({ take: true, give: null })

  // Taking it out asks first.
  fireEvent.click(screen.getByRole('switch', { name: 'Request Away’s analysis' }))
  const dialog = await screen.findByRole('dialog', { name: 'Stop requesting Away’s analysis?' })
  expect(within(dialog).getByText(/1,200 tracks have no analysis until/)).toBeInTheDocument()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Stop requesting' }))
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Request Away’s analysis' })).toHaveAttribute('aria-checked', 'false'))

  fireEvent.click(screen.getByRole('switch', { name: 'Share your analysis' }))
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Share your analysis' })).toHaveAttribute('aria-checked', 'false'))
  const puts = calls.filter((c) => c.call === 'PUT /api/federation/pairings/7/exchange/analysis').map((c) => c.body)
  expect(puts).toEqual([
    { take: true, give: null },
    { take: false, give: null },
    { take: null, give: false },
  ])
})

it('takes what a paired server says about artists and albums, each kind on its own', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis, { ...analysis, kind: 'said' }] })
  await custom()
  const take = await screen.findByRole('switch', { name: 'Request Away’s similar artists, styles, and moods' })
  expect(screen.getByRole('switch', { name: 'Share your similar artists, styles, and moods' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(take)
  await waitFor(() => expect(calls.some((c) => c.call === 'PUT /api/federation/pairings/7/exchange/said')).toBe(true))
  expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange/said')?.body).toEqual({ take: true, give: null })
  expect(calls.some((c) => c.call === 'PUT /api/federation/pairings/7/exchange/analysis')).toBe(false)
})

it('takes a paired server’s biographies, reviews and ratings, held up against the source', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis, { ...analysis, kind: 'said' }, { ...analysis, kind: 'texts' }] })
  await custom()
  const take = await screen.findByRole('switch', { name: 'Request Away’s biographies, reviews, and ratings' })
  expect(screen.getByRole('switch', { name: 'Share your biographies, reviews, and ratings' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(take)
  expect(await screen.findByText('1,200 texts and ratings received · 40 checked against the source, 1 wrong')).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange/texts')?.body).toEqual({ take: true, give: null })

  // Turned off: asked first, since what it gave is taken out.
  fireEvent.click(screen.getByRole('switch', { name: 'Request Away’s biographies, reviews, and ratings' }))
  const dialog = await screen.findByRole('dialog', { name: 'Stop requesting Away’s biographies, reviews, and ratings?' })
  expect(within(dialog).getByText(/Everything shared \(1,200\) is removed/)).toBeInTheDocument()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Stop requesting' }))
  await waitFor(() =>
    expect(screen.getByRole('switch', { name: 'Request Away’s biographies, reviews, and ratings' })).toHaveAttribute(
      'aria-checked',
      'false',
    ),
  )
  expect(calls.some((c) => c.call === 'PUT /api/federation/pairings/7/exchange/said')).toBe(false)
})

it('takes what a paired server’s listeners taught the dials', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis, { ...analysis, kind: 'dials' }] })
  await custom()
  const take = await screen.findByRole('switch', { name: 'Request Away’s taught dials' })
  expect(screen.getByRole('switch', { name: 'Share your taught dials' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(take)
  await waitFor(() => expect(calls.some((c) => c.call === 'PUT /api/federation/pairings/7/exchange/dials')).toBe(true))
  expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange/dials')?.body).toEqual({ take: true, give: null })
})

it('takes the gigs a paired server’s people share', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis, { ...analysis, kind: 'gigs' }] })
  await custom()
  const take = await screen.findByRole('switch', { name: 'Request Away’s gigs' })
  expect(screen.getByRole('switch', { name: 'Share your gigs' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(take)
  expect(await screen.findByText('1,200 upcoming gigs received · 40 checked, 1 wrong')).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange/gigs')?.body).toEqual({ take: true, give: null })
})

it('counts the artists’ pictures a paired server’s people chose', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis, { ...analysis, kind: 'pictures' }] })
  await custom()
  const take = await screen.findByRole('switch', { name: 'Count Away’s artist picture choices' })
  expect(screen.getByRole('switch', { name: 'Share your artist picture choices' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(take)
  expect(await screen.findByText(/1,200 artists counted/)).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange/pictures')?.body).toEqual({ take: true, give: null })
})

it('takes a paired server’s figures and library shape, shown while figures go between them', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis, { ...analysis, kind: 'figures' }] })
  await custom()
  const take = await screen.findByRole('switch', { name: 'Request Away’s figures and library shape' })
  const give = screen.getByRole('switch', { name: 'Share your figures and library shape' })
  expect(give).toHaveAttribute('aria-checked', 'true')
  // Given to it, so the figures and the map show, with the switches that decide what goes.
  expect(await screen.findByText('This server and its paired servers')).toBeInTheDocument()
  expect(await screen.findByText(/Gaps show once 3 paired servers have given their library’s shape: 1 so far/)).toBeInTheDocument()
  fireEvent.click(take)
  expect(await screen.findByText('both in use here · 40 checked, 1 wrong')).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange/figures')?.body).toEqual({ take: true, give: null })
})

it('shows no figures while none go to or come from a paired server, and this server isn’t on the network', async () => {
  const calls = serve(true, true, { ...away, exchange: [analysis, { ...analysis, kind: 'figures', give: false }] })
  await screen.findByRole('switch', { name: 'Request Away’s figures and library shape' })
  expect(screen.queryByText('This server and its paired servers')).not.toBeInTheDocument()
  expect(screen.queryByText('Gaps in this library')).not.toBeInTheDocument()
  expect(calls.some((c) => c.call === 'GET /api/federation/census')).toBe(false)
})

it('says when a paired server’s analysis was stopped', async () => {
  serve(true, true, {
    ...away,
    exchange: [
      {
        ...analysis,
        take: true,
        stopped_at: new Date().toISOString(),
        problem: '3 of the 9 tracks checked weren’t what it said they sound like.',
      },
    ],
  })
  const take = await screen.findByRole('switch', { name: 'Request Away’s analysis' })
  expect(take).toHaveAttribute('aria-checked', 'false')
  expect(screen.getByText(/Stopped .*: nothing more is requested/)).toBeInTheDocument()
  expect(screen.getByText(/3 of the 9 tracks checked/)).toBeInTheDocument()
})

it('offers no sharing where there’s no library of this server’s own', async () => {
  serve(true, false, { ...away, exchange: [analysis] })
  // Usernames can still be shared; no metadata, and no library.
  expect(await screen.findByText('User accounts')).toBeInTheDocument()
  expect(screen.queryByText(/Share your library/)).not.toBeInTheDocument()
  expect(screen.queryByRole('switch', { name: 'Request Away’s analysis' })).not.toBeInTheDocument()
})

it('says how taking from a paired server is doing, also while it’s closed', async () => {
  const at = new Date().toISOString()
  const said = { ...analysis, kind: 'said' as const }
  const cases: [object[], string][] = [
    [[analysis], 'Takes nothing from it'],
    [[{ ...analysis, take: true }], 'Starts copying within the hour'],
    [
      [
        { ...analysis, take: true, looked_at: at, to_ask: 1200 },
        { ...said, take: true, looked_at: at, to_ask: 34 },
      ],
      'Copying data…',
    ],
    [[{ ...analysis, take: true, looked_at: at, to_ask: 0 }], 'Up to date: all that’s useful here is copied'],
    [
      [{ ...said, take: true, looked_at: at, to_ask: 5, problem: 'It didn’t answer.' }],
      'Couldn’t take its similar artists, styles and moods: It didn’t answer.',
    ],
    [[{ ...analysis, take: true, stopped_at: at }], 'Stopped taking its analysis: too much wasn’t right'],
  ]
  for (const [exchange, said_] of cases) {
    serve(true, true, { ...away, exchange }, false)
    expect(await screen.findByText(said_)).toBeInTheDocument()
    cleanup()
    vi.unstubAllGlobals()
  }
})

it('picks someone at a paired server that shows who’s there, and shows who’s here only once allowed', async () => {
  const calls = serve(true, true, { ...away, exchange: [], listsPeople: true })
  // Picked from its names, less those it's shared with already (anna).
  const pick = await screen.findByRole('button', { name: 'Someone at Away to share with' })
  expect(screen.queryByLabelText('Someone at Away to share with', { selector: 'input' })).not.toBeInTheDocument()
  fireEvent.click(pick)
  expect(screen.queryByRole('option', { name: 'anna' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('option', { name: 'Bob' }))
  fireEvent.click(screen.getByRole('button', { name: 'Share' }))
  await waitFor(() => expect(calls.find((c) => c.call === 'POST /api/federation/pairings/7/grants')?.body).toEqual({ person: 'Bob' }))

  // Usernames here are shared with it only once switched on: under any preset.
  expect(screen.getByRole('button', { name: 'Nothing' })).toHaveAttribute('aria-pressed', 'true')
  const shows = screen.getByRole('switch', { name: 'Share usernames with Away' })
  expect(shows).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(shows)
  await waitFor(() =>
    expect(calls.find((c) => c.body && (c.body as { shows_people?: boolean }).shows_people)?.body).toMatchObject({ shows_people: true }),
  )
})

it('says so when everyone at a paired server has the library, rather than an empty list', async () => {
  // (Only anna is there, and it's shared with her already.)
  serve(true, true, { ...away, exchange: [], listsPeople: ['anna'] })
  expect(await screen.findByText('Shared with everyone at Away.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Someone at Away to share with' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Share' })).not.toBeInTheDocument()
})

it('says what a paired server has on offer, and switches every kind at once', async () => {
  const calls = serve(true, true, {
    ...away,
    offer: { analysis: 97462, said: 21380, gigs: null },
    exchange: [analysis, { ...analysis, kind: 'said', take: true, held: 300 }, { ...analysis, kind: 'gigs' }],
  })
  expect(await screen.findByText('97,462 recordings')).toBeInTheDocument()
  expect(screen.getByText('21,380 artists')).toBeInTheDocument()
  expect(screen.getByText('Not shared with you')).toBeInTheDocument()
  // Neither preset: Custom, with the switches to use.
  expect(screen.getByRole('button', { name: 'Custom' })).toHaveAttribute('aria-pressed', 'true')
  expect(screen.getByRole('switch', { name: 'Request Away’s analysis' })).toBeEnabled()

  fireEvent.click(screen.getByRole('button', { name: 'Request all' }))
  await waitFor(() =>
    expect(calls.find((c) => c.call === 'PUT /api/federation/pairings/7/exchange')?.body).toEqual({ take: true, give: false }),
  )
  await waitFor(() => expect(screen.getByRole('button', { name: 'Request all' })).toHaveAttribute('aria-pressed', 'true'))
  // A preset: the switches show what it set, and aren't to be changed one by one.
  expect(screen.getByRole('switch', { name: 'Request Away’s analysis' })).toHaveAttribute('aria-checked', 'true')
  expect(screen.getByRole('switch', { name: 'Request Away’s analysis' })).toBeDisabled()

  // Nothing: taking out what it gave asks first.
  fireEvent.click(screen.getByRole('button', { name: 'Nothing' }))
  const dialog = await screen.findByRole('dialog', { name: 'Stop requesting from Away?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Stop requesting' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Nothing' })).toHaveAttribute('aria-pressed', 'true'))
  expect(calls.filter((c) => c.call === 'PUT /api/federation/pairings/7/exchange').map((c) => c.body)).toEqual([
    { take: true, give: false },
    { take: false, give: false },
  ])
})
