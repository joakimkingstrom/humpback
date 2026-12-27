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
  expect(asked).toEqual([['POST', { show_queue: false, most: 20, lasts: '1', player: null }]])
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
    started_at: '',
    expires_at: null,
  }
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Broadcast from here' }))
  await waitFor(() => expect(asked).toEqual([['PATCH', { player: thisPlayer() }]]))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Broadcast from here' })).toBeNull())
})
