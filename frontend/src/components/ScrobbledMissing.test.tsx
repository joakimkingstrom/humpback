import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ScrobbledMissing } from './ScrobbledMissing'
import { closeQuickMenu, useOpenMenu } from '../player/quickMenu'

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      new Response(
        JSON.stringify([
          { name: 'Massive Attack', listens: 512, last_listened_at: '2026-11-01T10:00:00Z' },
          { name: 'Muse', listens: 1, last_listened_at: '2026-10-01T10:00:00Z' },
        ]),
        { headers: { 'content-type': 'application/json' } },
      ),
    ),
  )
})
afterEach(() => {
  cleanup()
  closeQuickMenu()
  vi.unstubAllGlobals()
})

it('lists who you listen to that the library lacks, each with its menu', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ScrobbledMissing serverId={1} />
    </QueryClientProvider>,
  )
  expect(await screen.findByText('512 listens')).toBeTruthy()
  expect(screen.getByText('1 listen')).toBeTruthy()
  const open = renderHook(() => useOpenMenu())
  fireEvent.click(screen.getByRole('button', { name: 'Massive Attack' }))
  expect(open.result.current?.target).toMatchObject({ kind: 'outside', title: 'Massive Attack' })
})
