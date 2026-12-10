import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { MusicPermissionsCard } from './MusicPermissionsCard'

const limits = {
  period: 'month',
  albums: null,
  tracks: null,
  gigabytes: null,
  kinds: ['album', 'ep', 'single', 'live', 'compilation', 'soundtrack', 'other'],
}
const fetchMock = vi.fn()

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

function renderCard() {
  let state = {
    default: { permission: 'request', limits },
    people: [
      { id: 1, username: 'owner', thumb_url: null, is_admin: true, own: null },
      { id: 2, username: 'friend', thumb_url: null, is_admin: false, own: null },
    ],
  }
  fetchMock.mockImplementation(async (input: Request) => {
    const url = new URL(input.url)
    if (input.method === 'PUT') {
      const body = await input.clone().json()
      if (url.pathname.endsWith('/default')) state = { ...state, default: body }
      else state = { ...state, people: state.people.map((p) => (p.id === 2 ? { ...p, own: body.own } : p)) }
    }
    return new Response(JSON.stringify(state), { headers: { 'content-type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MusicPermissionsCard />
    </QueryClientProvider>,
  )
}

const puts = async () =>
  Promise.all(
    fetchMock.mock.calls
      .map(([r]) => r as Request)
      .filter((r) => r.method === 'PUT')
      .map(async (r) => [new URL(r.url).pathname, await r.clone().json()]),
  )

it('lets one person add, within limits: two albums a week, no compilations', async () => {
  renderCard()
  expect(await screen.findByText('Admin: adds')).toBeInTheDocument()
  const friend = screen.getByText('friend').closest('li')!
  fireEvent.click(within(friend).getByRole('button', { name: 'Change' }))
  fireEvent.click(within(friend).getByRole('button', { name: 'Add' }))
  fireEvent.click(within(friend).getByRole('button', { name: 'Week' }))
  fireEvent.change(within(friend).getByRole('spinbutton', { name: 'Albums' }), { target: { value: '2' } })
  fireEvent.click(within(friend).getByRole('checkbox', { name: 'Compilations' }))
  fireEvent.click(within(friend).getByRole('button', { name: 'Save' }))
  await vi.waitFor(async () => {
    const [[path, body]] = await puts()
    expect(path).toBe('/api/admin/music-permissions/people/2')
    expect(body.own.permission).toBe('add')
    expect(body.own.limits).toMatchObject({ period: 'week', albums: 2, tracks: null })
    expect(body.own.limits.kinds).not.toContain('compilation')
  })
  expect(await screen.findByText('Own: Add')).toBeInTheDocument()
})

it('changes the default for everyone', async () => {
  renderCard()
  const segmented = (await screen.findAllByRole('group', { name: 'May' }))[0]
  fireEvent.click(within(segmented).getByRole('button', { name: 'Nothing' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await vi.waitFor(async () => {
    const [[path, body]] = await puts()
    expect(path).toBe('/api/admin/music-permissions/default')
    expect(body.permission).toBe('none')
  })
})
