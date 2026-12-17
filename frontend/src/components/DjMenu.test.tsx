import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { setGuestDj } from '../player/engine'
import { DjButton } from './StationTuner'

let guestDj: string | null
let shared: string

vi.mock('../player/engine', () => ({
  usePlayer: () => ({ libraryId: 1, guestDj, station: null }),
  setGuestDj: vi.fn(),
  tuneStation: vi.fn(),
}))

beforeEach(() => {
  guestDj = null
  shared = 'mine'
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/libraries') return json([{ id: 1, kind: 'own', shared }])
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.mocked(setGuestDj).mockClear()
})

function open() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <DjButton />
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByRole('button', { name: 'DJ' }))
  return screen.getByRole('menu', { name: 'DJ' })
}

const names = (menu: HTMLElement) =>
  within(menu)
    .getAllByRole('menuitemradio')
    .map((x) => x.querySelector('.font-medium')?.textContent)

it('lists the DJs that play along, each with its logo, and puts one on', async () => {
  const menu = open()
  expect(names(menu)).toEqual(['No DJ', 'The Roadie', 'The Stagehand', 'The Residency', 'The Revival Night', 'The Encore', 'The Groupie'])
  expect(within(menu).getAllByRole('menuitemradio')[3].querySelector('svg')).not.toBeNull()
  expect(within(menu).getByRole('menuitemradio', { name: /No DJ/ })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(within(menu).getByRole('menuitemradio', { name: /The Residency/ }))
  expect(setGuestDj).toHaveBeenCalledWith('freeze')
})

it('has the Plus One while friends’ libraries are shown', async () => {
  shared = 'all'
  const menu = open()
  expect(await within(menu).findByRole('menuitemradio', { name: /The Plus One/ })).toBeInTheDocument()
})

it('shows the DJ that’s on, on its button and in the menu', () => {
  guestDj = 'contempo'
  const menu = open()
  expect(within(menu).getByRole('menuitemradio', { name: /The Revival Night/ })).toHaveAttribute('aria-checked', 'true')
  // (Kept on, the Plus One stays listed even while friends' libraries aren't shown.)
  guestDj = 'friends'
  cleanup()
  expect(names(open())).toContain('The Plus One')
})
