import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { HeaderWhoseMusic } from './WhoseMusic'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function serve(start: 'none' | 'all', player: Record<string, unknown> = {}) {
  let shared: string = start
  let friend: number | null = null
  const asked: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } })
      const path = new URL(input.url).pathname
      const library = { id: 1, name: 'Home', is_owner: true, kind: 'own', shared, shared_friend: friend }
      if (input.method === 'PUT' && path === '/api/libraries/1/shared') {
        const body = (await input.json()) as { shown: boolean; friend?: number }
        asked.push(body)
        shared = body.shown ? 'all' : 'mine'
        friend = body.friend ?? null
        return json({ ...library, shared, shared_friend: friend })
      }
      if (path === '/api/auth/me') return json({ id: 1, username: 'joakim', is_admin: true, preferences: { player } })
      if (path === '/api/shared-libraries')
        return json({ most: 10, libraries: [{ id: 1, peer_id: 7, server: 'Joakim’s server', name: 'Music', accepted: true }] })
      return json([library])
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <HeaderWhoseMusic />
    </QueryClientProvider>,
  )
  return asked
}

it('isn’t there until a library is shared with you', async () => {
  serve('none')
  await new Promise((r) => setTimeout(r, 20))
  expect(screen.queryByRole('button', { name: 'Whose music' })).toBeNull()
})

it('picks the library to browse and play from, in the header', async () => {
  const asked = serve('all')
  const choice = await screen.findByRole('button', { name: 'Whose music' })
  expect(choice).toHaveTextContent('Everything')
  fireEvent.click(choice)
  // (A menu, as the header's others are: Only mine first, Everything, and each friend's.)
  expect(screen.getAllByRole('menuitemradio').map((x) => x.textContent)).toEqual(['Only mine', 'Everything', 'Joakim’s server'])
  expect(screen.getByRole('menuitemradio', { name: 'Everything' })).toHaveAttribute('aria-checked', 'true')
  expect(screen.getByRole('menuitemradio', { name: 'Only mine' })).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(screen.getByRole('menuitemradio', { name: 'Joakim’s server' }))
  expect(screen.queryByRole('menu', { name: 'Whose music' })).toBeNull()
  await waitFor(() => expect(asked).toEqual([{ shown: true, friend: 7 }]))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Whose music' })).toHaveTextContent('Joakim’s server'))
})

it('says whose by its icon, in the colours chosen, and can show the icon alone', async () => {
  serve('all', { whose_names: false, whose_colours: { all: '#7cc4f0', 'friend-7': '#f08bb8' } })
  await screen.findByRole('button', { name: 'Whose music' })
  // Icons only: no name beside it (it's in the tooltip). Everything: two people, in its colour.
  await waitFor(() => expect(screen.getByRole('button', { name: 'Whose music' })).not.toHaveTextContent('Everything'))
  const icon = () => screen.getByRole('button', { name: 'Whose music' }).querySelector('svg')!
  // Everything: two people, filled in, the one behind cut back around the one in front.
  expect(icon().querySelector(':scope > g')).toHaveAttribute('fill', 'currentColor')
  expect(icon().querySelectorAll(':scope > g circle')).toHaveLength(2)
  expect(icon().querySelector('[mask]')).toHaveAttribute('mask', `url(#${icon().querySelector('mask')!.id})`)
  expect(icon()).toHaveStyle({ color: '#7cc4f0' })
  fireEvent.click(screen.getByRole('button', { name: 'Whose music' }))
  // Only mine and a friend's: one person, filled in; Only mine's never coloured, a friend's in
  // its own colour.
  const mine = screen.getByRole('menuitemradio', { name: 'Only mine' }).querySelector('svg')!
  expect(mine.querySelectorAll('path')).toHaveLength(1)
  expect(mine.getAttribute('style')).toBeNull()
  expect(mine.querySelector('g')).toHaveAttribute('fill', 'currentColor')
  const friend = screen.getByRole('menuitemradio', { name: 'Joakim’s server' }).querySelector('svg')!
  expect(friend).toHaveStyle({ color: '#f08bb8' })
  expect(friend.querySelector('g')).toHaveAttribute('fill', 'currentColor')
})
