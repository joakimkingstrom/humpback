import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { setPreferredDj } from './engine'
import { useGuestDjSetting } from './guestDjSetting'

vi.mock('./engine', () => ({ setPreferredDj: vi.fn() }))

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let player: Record<string, unknown>
let saved: Record<string, unknown>[]

beforeEach(() => {
  player = {}
  saved = []
  localStorage.clear()
  vi.mocked(setPreferredDj).mockClear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/auth/me/preferences') {
        const body = (await input.json()) as { player: Record<string, unknown> }
        player = body.player
        saved.push(player)
      }
      return json({ id: 1, username: 'me', is_admin: false, preferences: { player } })
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>
)

it('tells the engine the DJ the person chose', async () => {
  player = { guest_dj: 'groupie' }
  renderHook(() => useGuestDjSetting(), { wrapper })
  await waitFor(() => expect(setPreferredDj).toHaveBeenLastCalledWith('groupie'))
  expect(saved).toEqual([])
})

it('moves a DJ chosen while it was kept in the browser to the person’s settings, once', async () => {
  localStorage.setItem('humpback-guest-dj', 'freeze')
  renderHook(() => useGuestDjSetting(), { wrapper })
  await waitFor(() => expect(saved).toHaveLength(1))
  expect(saved[0]).toMatchObject({ guest_dj: 'freeze', autoplay: true })
  expect(localStorage.getItem('humpback-guest-dj')).toBeNull()
  await waitFor(() => expect(setPreferredDj).toHaveBeenLastCalledWith('freeze'))
})

it('keeps the person’s own choice over one kept in the browser', async () => {
  player = { guest_dj: 'twofer' }
  localStorage.setItem('humpback-guest-dj', 'freeze')
  renderHook(() => useGuestDjSetting(), { wrapper })
  await waitFor(() => expect(localStorage.getItem('humpback-guest-dj')).toBeNull())
  expect(saved).toEqual([])
})
