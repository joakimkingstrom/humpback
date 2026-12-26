import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { QuickMenu } from './QuickMenu'
import { MergedCard } from './MergeDialog'
import { closeQuickMenu, openQuickMenu } from '../player/quickMenu'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let sent: { method: string; url: string; body: unknown }[] = []
let admin = true
let opened: { item_key: number; title: string; mbid: string | null; albums: number; thumb: null }

const budgie = { item_key: 194, title: 'Budgie', mbid: 'b1', albums: 9, thumb: null }
const other = { item_key: 195, title: 'Budgie', mbid: null, albums: 1, thumb: null }

beforeEach(() => {
  sent = []
  admin = true
  opened = other
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const at = new URL(input.url)
      const url = at.pathname
      if (input.method !== 'GET') {
        sent.push({ method: input.method, url, body: input.method === 'POST' ? await input.json() : null })
        if (input.method === 'DELETE') return new Response(null, { status: 204 })
        return json({ id: 1, kind: 'artist', title: 'Budgie', into_title: 'Budgie', created_at: '2026-12-12T10:00:00Z' }, 201)
      }
      if (url === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: admin })
      if (url === '/api/libraries') return json([{ id: 5, name: 'Music', kind: 'own', music_section_keys: ['1'] }])
      if (url === '/api/merges/candidates') return json({ item: opened, candidates: at.searchParams.get('q') ? [] : [budgie] })
      if (url === '/api/merges')
        return json({ merges: [{ id: 3, kind: 'album', title: 'The Stage', into_title: 'The Stage', created_at: '2026-12-12T10:00:00Z' }] })
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  act(() => closeQuickMenu())
  cleanup()
  vi.unstubAllGlobals()
})

function show(path = '/library/artists', extra: React.ReactNode = null) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <QuickMenu />
        {extra}
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const open = () => act(() => openQuickMenu({ kind: 'artist', libraryId: 5, key: 195, title: 'Budgie' }, { x: 10, y: 10 }))

it('merges an artist with the one chosen, keeping the version picked', async () => {
  show()
  // (Once it's known who's signed in and whose library it is.)
  await waitFor(() => {
    open()
    expect(screen.getByRole('menuitem', { name: 'Merge with…' })).toBeTruthy()
  })
  fireEvent.click(screen.getByRole('menuitem', { name: 'Merge with…' }))
  expect(await screen.findByRole('heading', { name: 'Merge “Budgie”' })).toBeTruthy()
  fireEvent.click(await screen.findByRole('button', { name: /9 albums/ }))
  // The one with a MusicBrainz ID is the one kept, unless the other is picked.
  expect(await screen.findByRole('heading', { name: 'Which one should be used?' })).toBeTruthy()
  expect(screen.getByRole('button', { name: /9 albums/ }).getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(screen.getByRole('button', { name: /1 album$/ }))
  fireEvent.click(screen.getByRole('button', { name: /9 albums/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Merge' }))
  await waitFor(() => expect(sent).toEqual([{ method: 'POST', url: '/api/merges', body: { kind: 'artist', away: 195, keep: 194 } }]))
})

it('suggests keeping the one with the most albums when both have a MusicBrainz ID', async () => {
  // (Opened on the odd one out, which is where the merge is started from.)
  opened = { ...other, title: 'Budgie / Another Band', mbid: 'b2' }
  show()
  await waitFor(() => {
    open()
    expect(screen.getByRole('menuitem', { name: 'Merge with…' })).toBeTruthy()
  })
  fireEvent.click(screen.getByRole('menuitem', { name: 'Merge with…' }))
  fireEvent.click(await screen.findByRole('button', { name: /9 albums/ }))
  await screen.findByRole('heading', { name: 'Which one should be used?' })
  expect(screen.getByRole('button', { name: /9 albums/ }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('button', { name: /1 album$/ }).getAttribute('aria-pressed')).toBe('false')
})

it('has no merge in Play, nor for someone who isn’t an admin', async () => {
  const settled = async () => {
    await waitFor(() => expect(vi.mocked(fetch).mock.calls.length).toBeGreaterThan(1))
    await act(() => new Promise((r) => setTimeout(r, 20)))
  }
  show('/play')
  open()
  await settled()
  expect(screen.getByRole('menuitem', { name: 'Play' })).toBeTruthy()
  expect(screen.queryByRole('menuitem', { name: 'Merge with…' })).toBeNull()
  cleanup()
  act(() => closeQuickMenu())
  admin = false
  vi.mocked(fetch).mockClear()
  show()
  open()
  await settled()
  expect(screen.queryByRole('menuitem', { name: 'Merge with…' })).toBeNull()
})

it('lists what was merged, to take back', async () => {
  show('/settings', <MergedCard libraryId={5} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Unmerge The Stage from The Stage' }))
  await waitFor(() => expect(sent).toEqual([{ method: 'DELETE', url: '/api/merges/3', body: null }]))
})
