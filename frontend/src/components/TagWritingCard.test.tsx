import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { TagWritingCard } from './TagWritingCard'

let state: Record<string, unknown>
let fetchMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  state = {
    when: 'demand',
    every: 'day',
    weekday: 0,
    hour: 3,
    tz: 'UTC',
    fields: { genre: 'fill', label: 'fill' },
    can: ['date', 'genre', 'label', 'rating', 'picture'],
    tag_editing: true,
    last: { at: new Date().toISOString(), set_id: 4, changes: 1240 },
  }
  fetchMock = vi.fn(async (input: Request) => {
    const url = new URL(input.url)
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    if (url.pathname === '/api/libraries/1/files/writing' && input.method === 'PUT') {
      state = { ...state, ...(await input.clone().json()) }
      return json(state)
    }
    if (url.pathname === '/api/libraries/1/files/writing') return json(state)
    if (url.pathname === '/api/libraries/1/files/writing/now') return json({ queued: true })
    return json({ detail: 'Not found' }, 404)
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const sent = async (path: string, method: string) => {
  const call = fetchMock.mock.calls
    .filter(([r]) => new URL((r as Request).url).pathname === path && (r as Request).method === method)
    .at(-1)
  return call && (call[0] as Request).clone().json()
}

it('chooses when and what is written into the files by itself, and writes now', async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <TagWritingCard libraryId={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByText(/1,240 tags written/)).toBeInTheDocument()

  // On a schedule: in this browser's time zone, at the hour chosen.
  fireEvent.click(screen.getByRole('button', { name: 'On a schedule' }))
  await vi.waitFor(async () => expect((await sent('/api/libraries/1/files/writing', 'PUT'))?.when).toBe('schedule'))
  expect(await sent('/api/libraries/1/files/writing', 'PUT')).toHaveProperty('tz')
  expect(await screen.findByText(/time\)/)).toBeInTheDocument()

  // Ratings over what's there; genres off.
  const rating = screen.getByText('Rating').closest('li')!
  fireEvent.click(within(rating).getByRole('button', { name: 'Overwrite' }))
  await vi.waitFor(async () =>
    expect((await sent('/api/libraries/1/files/writing', 'PUT'))?.fields).toEqual({ genre: 'fill', label: 'fill', rating: 'overwrite' }),
  )
  // The album covers chosen here: a picture, embedded in the album's files.
  const covers = screen.getByText('Album covers you chose').closest('li')!
  expect(within(covers).getByRole('button', { name: 'Fill empty' })).toBeInTheDocument()
  const genre = screen.getByText('Genre').closest('li')!
  fireEvent.click(within(genre).getByRole('button', { name: 'Off' }))
  await vi.waitFor(async () =>
    expect((await sent('/api/libraries/1/files/writing', 'PUT'))?.fields).toEqual({ label: 'fill', rating: 'overwrite' }),
  )

  // Now: asked first, what's written said.
  fireEvent.click(screen.getByRole('button', { name: 'Write now' }))
  const ask = await screen.findByRole('dialog', { name: 'Write what the library knows now?' })
  expect(within(ask).getByText(/into every file, over what’s there/)).toBeInTheDocument()
  fireEvent.click(within(ask).getByRole('button', { name: 'Write' }))
  expect(await screen.findByText(/Being worked out/)).toBeInTheDocument()
  expect(fetchMock.mock.calls.some(([r]) => new URL((r as Request).url).pathname.endsWith('/writing/now'))).toBe(true)
})
