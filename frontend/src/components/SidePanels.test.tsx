import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const item = {
  item_id: 500,
  item_key: 300,
  title: 'Paranoid Android',
  artist: 'Radiohead',
  album: 'OK Computer',
  album_item_key: 200,
  artist_item_key: 100,
  duration_ms: 383_000,
  thumb: null,
  codec: 'flac',
  container: 'flac',
  bitrate: 900,
  sampling_rate: 44100,
  bit_depth: 16,
  loudness: -9,
  gain: -3,
  peak: 1,
  start_ramp: [],
  end_ramp: [],
}
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path.endsWith('/timeline')) return new Response(null, { status: 204 })
      if (path.includes('/queues'))
        return json({
          queue_id: 77,
          version: 1,
          selected_item_id: 500,
          total: 2,
          shuffled: false,
          items: [item, { ...item, item_id: 501, item_key: 301, title: 'Karma Police' }],
        })
      return new Response('{}', { status: 404 })
    }),
  )
  HTMLMediaElement.prototype.play = vi.fn(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event('playing'))
    return Promise.resolve()
  })
  HTMLMediaElement.prototype.pause = vi.fn()
  HTMLMediaElement.prototype.canPlayType = vi.fn(() => 'probably') as never
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function show() {
  const { NowPlayingBar } = await import('./NowPlayingBar')
  const { QueueSide } = await import('./QueuePanel')
  const { InfoSide } = await import('./InfoPanel')
  const engine = await import('../player/engine')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <NowPlayingBar />
        <QueueSide />
        <InfoSide />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
}
const side = (name: string) => document.querySelector<HTMLElement>(`aside[aria-label="${name}"]`)!

it('the queue: a popover, pinned to the side with a double-click, then shown or hidden there', async () => {
  await show()
  const button = screen.getByRole('button', { name: 'Queue' })
  expect(side('Queue')).toHaveAttribute('aria-hidden', 'true')
  fireEvent.click(button, { detail: 1 })
  expect(screen.getByRole('button', { name: 'Pin the queue to the side' })).toBeInTheDocument() // (the popover)
  fireEvent.click(button, { detail: 2 })
  fireEvent.doubleClick(button)
  expect(side('Queue')).toHaveAttribute('aria-hidden', 'false')
  expect(within(side('Queue')).getByText('Karma Police')).toBeInTheDocument()
  expect(screen.getAllByText('Karma Police')).toHaveLength(1) // (the popover went)
  // A row's handle takes no room of its own, wrapper and all: no gap above each row.
  expect(within(side('Queue')).getByRole('button', { name: 'Move Karma Police' }).parentElement).toHaveClass('absolute')
  fireEvent.click(button, { detail: 1 })
  expect(side('Queue')).toHaveAttribute('aria-hidden', 'true') // (still pinned)
  fireEvent.click(button, { detail: 1 })
  fireEvent.click(within(side('Queue')).getByRole('button', { name: 'Unpin the queue' }))
  expect(side('Queue')).toHaveAttribute('aria-hidden', 'true')
  fireEvent.click(button, { detail: 1 })
  expect(screen.getByRole('button', { name: 'Pin the queue to the side' })).toBeInTheDocument()
})

it('About and lyrics: from the bar, closing itself after a while unless pinned', async () => {
  await show()
  const button = screen.getByRole('button', { name: 'About and lyrics' })
  fireEvent.click(button, { detail: 1 })
  expect(side('About and lyrics')).toHaveAttribute('aria-hidden', 'false')
  fireEvent.animationEnd(screen.getByTestId('info-timer'))
  expect(side('About and lyrics')).toHaveAttribute('aria-hidden', 'true')
  // A double-click pins it: no timer.
  fireEvent.click(button, { detail: 1 })
  fireEvent.click(button, { detail: 2 })
  fireEvent.doubleClick(button)
  expect(side('About and lyrics')).toHaveAttribute('aria-hidden', 'false')
  expect(screen.queryByTestId('info-timer')).toBeNull()
  fireEvent.click(screen.getByRole('tab', { name: 'Lyrics' }))
  expect(screen.getByRole('tab', { name: 'Lyrics' })).toHaveAttribute('aria-selected', 'true')
})

it('drags (or keys) a panel wider, and a double-click puts it back', async () => {
  await show()
  fireEvent.doubleClick(screen.getByRole('button', { name: 'Queue' }))
  const edge = screen.getByRole('separator', { name: 'The queue’s width' })
  expect(edge).toHaveAttribute('aria-valuenow', '340')
  fireEvent.keyDown(edge, { key: 'ArrowLeft' })
  expect(edge).toHaveAttribute('aria-valuenow', '364')
  expect(JSON.parse(localStorage.getItem('humpback.side-widths')!)).toEqual({ queue: 364 })
  for (let i = 0; i < 20; i++) fireEvent.keyDown(edge, { key: 'ArrowLeft' })
  expect(edge).toHaveAttribute('aria-valuenow', '560') // (as wide as it goes)
  fireEvent.doubleClick(edge)
  expect(edge).toHaveAttribute('aria-valuenow', '340')
})
