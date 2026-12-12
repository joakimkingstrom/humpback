import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ScrobbledMissing } from './ScrobbledMissing'
import { closeQuickMenu, useOpenMenu } from '../player/quickMenu'

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let sent: unknown[]

beforeEach(() => {
  sent = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/stats/missing-artists/choices') {
        if (input.method === 'PUT') {
          sent.push(await input.json())
          return new Response(null, { status: 204 })
        }
        return json([{ key: 'muse', name: 'Muse', hidden: true, library_id: null, rating_key: null, linked_to: null }])
      }
      if (url.pathname === '/api/stats/missing-artists')
        return json([
          { key: 'massive attack', name: 'Massive Attack', listens: 512, last_listened_at: '2026-11-01T10:00:00Z' },
          { key: 'british sea power', name: 'British Sea Power', listens: 1, last_listened_at: '2026-10-01T10:00:00Z' },
        ])
      if (url.pathname.endsWith('/playlists/search'))
        return json({ artists: [{ rating_key: 140, title: 'Sea Power' }], tracks: [], albums: [] })
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  closeQuickMenu()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ScrobbledMissing libraryId={1} />
    </QueryClientProvider>,
  )

it('lists who you listen to that the library lacks, each with its menu', async () => {
  show()
  expect(await screen.findByText('512 listens')).toBeTruthy()
  expect(screen.getByText('1 listen')).toBeTruthy()
  const open = renderHook(() => useOpenMenu())
  fireEvent.click(screen.getByRole('button', { name: 'Massive Attack' }))
  expect(open.result.current?.target).toMatchObject({ kind: 'outside', title: 'Massive Attack' })
})

it('hides one, links one to a library artist, and shows them again', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Hide Massive Attack' }))
  await waitFor(() => expect(sent.at(-1)).toEqual({ key: 'massive attack', name: 'Massive Attack', choice: 'hide' }))

  fireEvent.click(screen.getByRole('button', { name: 'Link British Sea Power to an artist in your library' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Sea Power' }))
  await waitFor(() =>
    expect(sent.at(-1)).toEqual({ key: 'british sea power', name: 'British Sea Power', choice: 'link', library_id: 1, rating_key: 140 }),
  )

  fireEvent.click(await screen.findByRole('button', { name: 'Hidden and linked (1)' }))
  fireEvent.click(screen.getByRole('button', { name: 'Show again' }))
  await waitFor(() => expect(sent.at(-1)).toEqual({ key: 'muse', name: 'Muse', choice: 'clear' }))
})
