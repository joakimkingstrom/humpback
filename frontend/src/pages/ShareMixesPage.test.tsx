import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ShareMixesPage } from './ShareMixesPage'

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
const look = {
  title: 'To William',
  note: '',
  message: '',
  hand: 'marker',
  shell: 'red',
  sound: 'played',
  paper: 'cream',
  ink: 'blue',
  disc: 'silver',
  cover: 'half',
}

let revoke: () => Promise<Response> = async () => new Response(null, { status: 204 })

beforeEach(() => {
  revoke = async () => new Response(null, { status: 204 })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      if (url === '/api/libraries')
        return json([
          {
            id: 1,
            machine_identifier: 'x',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
            last_connected_at: null,
          },
        ])
      if (url === '/api/libraries/1/sync') return json({ active: null, last: { status: 'succeeded' }, counts: {} })
      if (url === '/api/libraries/1/mixes')
        return json([
          {
            id: 3,
            kind: 'tape',
            title: 'To William',
            look,
            count: 9,
            playlist_id: null,
            picture: false,
            updated_at: '2026-12-03T10:00:00Z',
          },
        ])
      if (url === '/api/shares/8' && input.method === 'DELETE') return revoke()
      if (url === '/api/shares')
        return json([
          {
            id: 8,
            kind: 'album',
            title: 'OK Computer',
            subtitle: 'Radiohead',
            by: 'me',
            plays: 2,
            expires_at: null,
            token: 't',
            created_at: '2026-12-01T10:00:00Z',
            opens: 5,
            last_opened_at: '2026-12-03T10:00:00Z',
            listened_s: 4500,
            bytes_sent: 48_000_000,
            visitors: 3,
            countries: [
              { code: 'NO', visitors: 2 },
              { code: null, visitors: 1 },
            ],
          },
        ])
      return json({})
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('makes mix tapes and CDs, keeps those saved, and lists the links made', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ShareMixesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByRole('heading', { name: 'Share' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Record a mix tape' })).toHaveAttribute('href', '/play/mixtape/new?kind=tape')
  expect(screen.getByRole('link', { name: 'Burn a CD' })).toHaveAttribute('href', '/play/mixtape/new?kind=cd')
  expect(await within(screen.getByRole('region', { name: 'Your mix tapes' })).findAllByText('To William')).not.toHaveLength(0)
  expect(await within(screen.getByRole('region', { name: 'Your links' })).findByText(/OK Computer/)).toBeTruthy()
})

it("shows each link's numbers, and takes a revoked one off at once (back, with why, if it failed)", async () => {
  // (The revoke answers late: the link is gone before it does.)
  let answer: (r: Response) => void = () => undefined
  revoke = () => new Promise((ok) => (answer = ok))
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ShareMixesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const links = await screen.findByRole('region', { name: 'Your links' })
  expect(await within(links).findByText('1 h 15 m')).toBeTruthy() // (listened to)
  expect(within(links).getByText('5')).toBeTruthy() // (opened)
  expect(within(links).getByText('3')).toBeTruthy() // (addresses)
  expect(within(links).getByText(/48(\.0)? MB/)).toBeTruthy()
  fireEvent.click(within(links).getByRole('button', { name: 'Revoke' }))
  await vi.waitFor(() => expect(within(links).queryByText(/OK Computer/)).toBeNull())
  answer(
    new Response(JSON.stringify({ detail: 'That link is someone else’s' }), {
      status: 404,
      headers: { 'content-type': 'application/json' },
    }),
  )
  expect(await within(links).findByText('That link is someone else’s')).toBeTruthy()
  expect(await within(links).findByText(/OK Computer/)).toBeTruthy()
})
