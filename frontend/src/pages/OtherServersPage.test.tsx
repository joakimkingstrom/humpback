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

function serve(reachable = true, hasLibrary = false) {
  const state = { peers: [away], invites: [] as unknown[] }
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
      if (call === 'PATCH /api/federation/pairings/7') return json({ ...away, requests_per_hour: body.requests_per_hour })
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

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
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
  const calls = serve(false)
  expect(await screen.findByText('Away')).toBeInTheDocument()
  expect(screen.getByText('Used your link')).toBeInTheDocument()
  expect(screen.getByText(/isn’t https/)).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Say hello' }))
  expect(await screen.findByText('Away knows this server as Home.')).toBeInTheDocument()

  // The limit's Save is there only once it's another number.
  expect(screen.queryByRole('button', { name: 'Save', hidden: false })).toBeDisabled() // (the name's, unchanged)
  fireEvent.change(screen.getByLabelText('Requests an hour from Away'), { target: { value: '60' } })
  const saves = screen.getAllByRole('button', { name: 'Save' })
  fireEvent.click(saves[saves.length - 1])
  await waitFor(() =>
    expect(calls.find((c) => c.call === 'PATCH /api/federation/pairings/7')?.body).toEqual({
      requests_per_hour: 60,
      stream_mb_per_day: null,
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
    }),
  )

  // Stopping asks first.
  fireEvent.click(screen.getAllByRole('button', { name: 'Stop sharing' })[0])
  const dialog = await screen.findByRole('dialog', { name: 'Stop sharing with anna?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Stop sharing' }))
  await waitFor(() => expect(screen.queryByText('anna')).not.toBeInTheDocument())
})

it('offers no sharing where there’s no library of this server’s own', async () => {
  serve()
  expect(await screen.findByText('Away')).toBeInTheDocument()
  expect(screen.queryByText(/Share your library/)).not.toBeInTheDocument()
})
