import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { RequestsPage } from './RequestsPage'

const OK = 'b1392450-e666-3926-a536-22c65f834433'
const MUSE = '9c9f1380-2516-4fc9-a3e6-f9f61941d090'
const request = (over: Record<string, unknown>) => ({
  id: 1,
  kind: 'album',
  mbid: OK,
  title: 'OK Computer',
  artist: 'Radiohead',
  release_kind: 'album',
  tracks: 12,
  note: null,
  status: 'waiting',
  reply: null,
  direct: false,
  size_bytes: null,
  created_at: '2026-11-29T10:00:00Z',
  decided_at: null,
  user: null,
  decided_by: null,
  ...over,
})
const fetchMock = vi.fn()

function renderAs({ admin = false, permission = 'request', limits = {}, mine = [] as unknown[], waiting = [] as unknown[] }) {
  fetchMock.mockImplementation(async (input: Request) => {
    const url = new URL(input.url)
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    if (url.pathname === '/api/requests/me')
      return json({
        permission: { permission, limits: { period: 'month', albums: null, tracks: null, gigabytes: null, kinds: ['album'], ...limits } },
        usage: { period: 'month', albums: 1, tracks: 12, gigabytes: 0 },
        lidarr: true,
        admin,
        requests: mine,
      })
    if (url.pathname === '/api/requests/search')
      return json([
        { kind: 'artist', mbid: MUSE, title: 'Muse', artist: null, year: null, release_kind: null, detail: 'UK rock band' },
        { kind: 'album', mbid: OK, title: 'OK Computer', artist: 'Radiohead', year: 1997, release_kind: 'album', detail: null },
      ])
    if (url.pathname === '/api/requests' && input.method === 'POST') {
      const body = await input.clone().json()
      return json(
        request({
          id: 9,
          ...body,
          status: permission === 'add' && body.kind === 'album' ? 'approved' : 'waiting',
          direct: permission === 'add' && body.kind === 'album',
        }),
        201,
      )
    }
    if (url.pathname === '/api/requests') return json(url.searchParams.get('which') === 'waiting' ? waiting : [])
    if (url.pathname.endsWith('/approve')) return json(request({ status: 'approved' }))
    if (url.pathname.endsWith('/decline')) return json(request({ status: 'declined' }))
    return json([])
  })
  vi.stubGlobal('fetch', fetchMock)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <RequestsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const posted = async (path: string) =>
  Promise.all(
    fetchMock.mock.calls
      .map(([r]) => r as Request)
      .filter((r) => r.method === 'POST' && new URL(r.url).pathname.endsWith(path))
      .map((r) => r.clone().json()),
  )

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

it('finds music and requests it, with a note', async () => {
  renderAs({})
  expect(await screen.findByText(/an admin approves or declines it/)).toBeInTheDocument()
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search for music to request' }), { target: { value: 'ok computer' } })
  const found = await screen.findByRole('list', { name: 'Found' }, { timeout: 2000 })
  expect(within(found).getByText('Radiohead · Album · 1997')).toBeInTheDocument()
  fireEvent.click(within(found).getByRole('button', { name: 'Request OK Computer' }))
  fireEvent.change(screen.getByLabelText(/A note/), { target: { value: 'For the car' } })
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Request' }))
  expect(await screen.findByText(/Requested. An admin will decide/)).toBeInTheDocument()
  expect(await posted('/api/requests')).toEqual([
    { kind: 'album', mbid: OK, title: 'OK Computer', artist: 'Radiohead', release_kind: 'album', note: 'For the car' },
  ])
})

it('adds albums straight away for someone allowed to, saying what is left', async () => {
  renderAs({ permission: 'add', limits: { albums: 5 } })
  expect(await screen.findByText(/you’ve added 1 of 5 albums this month/)).toBeInTheDocument()
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search for music to request' }), { target: { value: 'ok computer' } })
  const found = await screen.findByRole('list', { name: 'Found' }, { timeout: 2000 })
  // Artists are still requests.
  expect(within(found).getByRole('button', { name: 'Request Muse' })).toBeInTheDocument()
  fireEvent.click(within(found).getByRole('button', { name: 'Add OK Computer' }))
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Add' }))
  expect(await screen.findByText('Added: Lidarr is looking for it now.')).toBeInTheDocument()
})

it('lists your requests, and takes back one still waiting', async () => {
  renderAs({ mine: [request({}), request({ id: 2, title: 'Kid A', status: 'declined', reply: 'Not now' })] })
  expect(await screen.findByText('Not now')).toBeInTheDocument()
  expect(screen.getAllByRole('button', { name: 'Cancel request' })).toHaveLength(1)
})

it('shows admins what waits, to approve or decline with a reason', async () => {
  renderAs({
    admin: true,
    permission: 'add',
    waiting: [
      request({ user: 'friend', note: 'Please!' }),
      request({ id: 3, kind: 'artist', mbid: MUSE, title: 'Muse', artist: null, user: 'friend' }),
    ],
  })
  const waiting = await screen.findByRole('list', { name: 'Waiting' })
  expect(within(waiting).getByText('“Please!”')).toBeInTheDocument()
  // An artist: which of their albums.
  expect(within(waiting).getByRole('button', { name: /Which of their albums/ })).toBeInTheDocument()
  fireEvent.click(within(waiting).getAllByRole('button', { name: 'Approve' })[0])
  await vi.waitFor(async () => expect(await posted('/1/approve')).toEqual([{ monitor: 'future' }]))
  fireEvent.click(within(waiting).getAllByRole('button', { name: 'Decline' })[0])
  fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'Already in the library' } })
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Decline' }))
  await vi.waitFor(async () => expect(await posted('/1/decline')).toEqual([{ reason: 'Already in the library' }]))
})

it('says so when someone may not request music', async () => {
  renderAs({ permission: 'none' })
  expect(await screen.findByText(/You don’t have permission to request music/)).toBeInTheDocument()
})
