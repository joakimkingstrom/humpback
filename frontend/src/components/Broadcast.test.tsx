import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { thisPlayer } from '../api/player'
import { BroadcastButton, BroadcastDialog, BroadcastPanel } from './Broadcast'

const asked: [string, unknown][] = []
let cast: Record<string, unknown> | null
const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })

beforeEach(() => {
  asked.length = 0
  cast = null
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      if (input.url.endsWith('/playlists')) return json([{ id: 4, name: 'Late night', playlist_key: 44 }])
      if (input.url.endsWith('/api/sharing')) return json({ broadcasts: true, quality: '256' })
      if (input.url.endsWith('/playlists/other')) return json([])
      const answered = /\/broadcast\/requests\/(.*)$/.exec(input.url)
      if (answered) {
        asked.push([input.method, answered[1]])
        cast = { ...cast, requests: [] }
        return json(cast)
      }
      const taken = /\/broadcast\/added\/(.*)$/.exec(input.url)
      if (taken) {
        asked.push([input.method, taken[1]])
        cast = { ...cast, added: [] }
        return json(cast)
      }
      if (!input.url.endsWith('/api/libraries/1/broadcast')) return json({})
      const body = ['POST', 'PATCH'].includes(input.method) ? await input.clone().json() : null
      if (input.method !== 'GET') asked.push([input.method, body])
      if (input.method === 'POST')
        cast = {
          token: 'tok',
          address: 'https://music.example.org',
          player: thisPlayer(),
          client: 'Firefox on macOS',
          on_air: true,
          listeners: 2,
          started_at: '2026-12-27T12:00:00Z',
          requests_open: true,
          requests: [],
          expires_at: null,
          ...body,
          ...(body.player ? {} : { player: thisPlayer() }),
        }
      if (input.method === 'PATCH') cast = { ...cast, ...body }
      if (input.method === 'DELETE') {
        cast = null
        return new Response(null, { status: 204 })
      }
      return json(cast)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function Both() {
  const [open, setOpen] = useState(false)
  return (
    <>
      <BroadcastButton libraryId={1} onStart={() => setOpen(true)} />
      <BroadcastPanel libraryId={1} onStart={() => setOpen(true)} />
      {open && <BroadcastDialog libraryId={1} onClose={() => setOpen(false)} />}
    </>
  )
}
const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Both />
    </QueryClientProvider>,
  )

it('starts one, gives the link, changes it, and stops it', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Broadcast' }))
  fireEvent.click(screen.getByRole('switch', { name: 'Show what’s coming up' }))
  fireEvent.click(screen.getByRole('button', { name: 'A day' }))
  fireEvent.click(screen.getByRole('button', { name: 'Start' }))
  const link = (await screen.findByLabelText('The link')) as HTMLInputElement
  expect(link.value).toBe('https://music.example.org/live/tok')
  expect(asked).toEqual([
    [
      'POST',
      { show_queue: false, most: 20, lasts: '1', quality: 'original', can: 'listen', from_playlist: null, auto_add: false, player: null },
    ],
  ])
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.getByRole('button', { name: 'On air · 2 listening' })).toBeTruthy()
  fireEvent.click(screen.getByRole('switch', { name: 'Show what’s coming up' }))
  await waitFor(() => expect(asked[1]).toEqual(['PATCH', { show_queue: true }]))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Stop' })).toHaveProperty('disabled', false))
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
  expect(await screen.findByText('Let others listen along')).toBeTruthy()
})

it('offers to broadcast from here when another player is on air', async () => {
  cast = {
    token: 'tok',
    address: null,
    player: 'another-player',
    client: 'Firefox on macOS',
    on_air: true,
    listeners: 0,
    show_queue: true,
    most: 20,
    quality: 'original',
    can: 'listen',
    from_playlist: null,
    auto_add: false,
    requests_open: true,
    requests: [],
    started_at: '',
    expires_at: null,
  }
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Broadcast from here' }))
  await waitFor(() => expect(asked).toEqual([['PATCH', { player: thisPlayer() }]]))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Broadcast from here' })).toBeNull())
})

it('lets listeners add tracks, and takes them out again', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Broadcast' }))
  fireEvent.click(screen.getByRole('radio', { name: /Add tracks/ }))
  expect(screen.getByRole('button', { name: 'They can add from' })).toBeTruthy()
  // (There's nothing to vote for.)
  expect(screen.queryByRole('switch', { name: 'Add the top request automatically' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Start' }))
  await screen.findByLabelText('The link')
  expect(asked[0][1]).toMatchObject({ can: 'add', from_playlist: null })
  expect(await screen.findByText('Nothing coming up from listeners.')).toBeTruthy()

  cleanup()
  asked.length = 0
  const added = (item_id: number, title: string) => ({
    item_id,
    item_key: 3,
    title,
    artist: 'Mira Holt',
    album: null,
    thumb: null,
    by: 'Sam',
  })
  cast = { ...cast, added: [added(12, 'Salt')] }
  show()
  expect(await screen.findByText('Mira Holt · Sam')).toBeTruthy()
  // (Nothing waits for an answer: the button counts none.)
  expect(screen.getByRole('button', { name: 'On air · 2 listening' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Take Salt out of the queue' }))
  await waitFor(() => expect(asked).toEqual([['DELETE', '12']]))
  expect(await screen.findByText('Nothing coming up from listeners.')).toBeTruthy()

  cleanup()
  cast = { ...cast, added: [added(13, 'Cinder')] }
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Block whoever added Cinder' }))
  await waitFor(() => expect(asked[1]).toEqual(['POST', '13/block']))
})

it('takes requests: starts one that does, and answers them', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Broadcast' }))
  expect(screen.queryByRole('switch', { name: 'Add the top request automatically' })).toBeNull()
  fireEvent.click(screen.getByRole('radio', { name: /Request tracks/ }))
  fireEvent.click(screen.getByRole('switch', { name: 'Add the top request automatically' }))
  fireEvent.click(screen.getByRole('button', { name: 'Start' }))
  await screen.findByLabelText('The link')
  expect(asked[0][1]).toMatchObject({ can: 'request', auto_add: true, from_playlist: null })
  expect(await screen.findByText('No requests waiting.')).toBeTruthy()

  cleanup()
  asked.length = 0
  cast = {
    ...cast,
    requests: [{ id: 9, item_key: 3, title: 'Salt', artist: 'The Pale Engines', album: null, thumb: null, by: 'Sam', votes: 2 }],
  }
  show()
  expect(await screen.findByText('The Pale Engines · Sam')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'On air · 2 listening · 1 request' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Add Salt to the queue' }))
  await waitFor(() => expect(asked).toEqual([['POST', '9/add']]))
  expect(await screen.findByText('No requests waiting.')).toBeTruthy()
  fireEvent.click(screen.getByRole('switch', { name: 'Take requests' }))
  await waitFor(() => expect(asked[1]).toEqual(['PATCH', { requests_open: false }]))
})

it('offers the quality up to the admin’s, and changes it', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Broadcast' }))
  fireEvent.click(screen.getByRole('button', { name: 'Start' }))
  await screen.findByLabelText('The link')
  asked.length = 0
  const pick = await screen.findByRole('button', { name: 'Quality' })
  await waitFor(() => expect(pick.textContent).toContain('256 kbps'))
  fireEvent.click(pick)
  expect(screen.queryByRole('option', { name: '320 kbps' })).toBeNull()
  fireEvent.click(screen.getByRole('option', { name: '128 kbps' }))
  await waitFor(() => expect(asked).toEqual([['PATCH', { quality: '128' }]]))
})
