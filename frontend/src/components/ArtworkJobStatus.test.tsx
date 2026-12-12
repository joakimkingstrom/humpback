import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { NotificationBell } from './NotificationBell'

const job = (status: string, progress: object, stats: object = {}) => ({
  id: 7, kind: 'covers', status, progress, stats, error: null, created_at: '2026-11-21T12:00:00Z', finished_at: null, download: null,
}) // prettier-ignore
let jobs: unknown[] = []
let lyrics: unknown = null
let stops: unknown[] = []
const fetchMock = vi.fn(async (input: Request | string) => {
  const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
  const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
  if (url.pathname === '/api/libraries')
    return json([
      {
        id: 1,
        machine_identifier: 'm',
        name: 'Home',
        is_owner: true,
        approved: true,
        connection_kind: 'local',
        kind: 'own',
        music_section_keys: ['3'],
      },
    ])
  if (url.pathname === '/api/libraries/1/artwork/jobs') return json(jobs)
  if (url.pathname === '/api/libraries/1/files/lyrics/latest') return json(lyrics)
  if (url.pathname === '/api/notifications') return json({ items: [], unread: 0 })
  if (url.pathname === '/api/jobs/artwork/7/stop') {
    const body = await (input as Request).json()
    stops.push(body)
    jobs = [{ ...(jobs[0] as object), stop_requested: body.cancel ? 'cancel' : 'stop' }]
    return json({ status: 'running', error: null, stop_requested: body.cancel ? 'cancel' : 'stop' })
  }
  return new Response(null, { status: 204 })
})
/** Wait until the jobs have been asked for (and the answer handled). */
const jobsLoaded = async () => {
  await vi.waitFor(() =>
    expect(fetchMock.mock.calls.some(([i]) => String(typeof i === 'string' ? i : i.url).includes('/artwork/jobs'))).toBe(true),
  )
  await new Promise((r) => setTimeout(r, 20))
}

beforeEach(() => {
  jobs = []
  lyrics = null
  stops = []
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const renderBell = () => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <NotificationBell isAdmin />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return qc
}

describe('An artwork job in the bell', () => {
  it('shows how far a running job has got, then what it did', async () => {
    jobs = [job('running', { done: 3, total: 10 })]
    const qc = renderBell()
    const bell = await screen.findByRole('button', { name: 'Notifications (a job is running)' })
    fireEvent.click(bell)
    expect(screen.getByText('Applying best album covers…')).toBeInTheDocument()
    expect(screen.getByText('3 / 10')).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Applying best album covers' })).toHaveAttribute('aria-valuenow', '3')
    expect(screen.getByRole('link', { name: 'Open' })).toHaveAttribute('href', '/library/edit/album-covers')
    fireEvent.click(bell) // closed

    // Done: one new in the bell until it's opened.
    jobs = [job('succeeded', { done: 10, total: 10 }, { applied: 7, not_found: 3, already: 0, failed: 0 })]
    await qc.invalidateQueries()
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications: 1 new' }))
    expect(screen.getByText('Best album covers applied')).toBeInTheDocument()
    expect(screen.getByText('7 applied, 3 without a match')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Notifications' })).toBeInTheDocument() // read
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss: Best album covers applied' }))
    expect(screen.queryByText('Best album covers applied')).not.toBeInTheDocument()
    expect(screen.getByText("Nothing needs a look. Everything's working.")).toBeInTheDocument()
  })

  it('stops or cancels a running job, saying first what cancelling takes back', async () => {
    jobs = [job('running', { done: 3, total: 10 })]
    const qc = renderBell()
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications (a job is running)' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel the covers job…' }))
    const dialog = screen.getByRole('dialog', { name: 'Cancel the covers job?' })
    expect(dialog).toHaveTextContent('The covers it has saved so far are put back.')
    // Clicking in the dialog leaves the bell's list open (the job's in it).
    fireEvent.mouseDown(dialog)
    fireEvent.click(screen.getByRole('button', { name: 'Cancel the covers job' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(await screen.findByText('Cancelling…')).toBeInTheDocument()
    expect(stops).toEqual([{ cancel: true }])

    // Done: it says it was cancelled, and how.
    jobs = [
      { ...job('failed', { done: 3, total: 10 }), stop_requested: 'cancel', error: 'Cancelled: 3 pictures were put back as they were.' },
    ]
    await qc.invalidateQueries()
    expect(await screen.findByText('Applying best album covers: cancelled')).toBeInTheDocument()
    expect(screen.getByText('Cancelled: 3 pictures were put back as they were.')).toBeInTheDocument()
  })

  it('leaves out jobs that finished before this visit', async () => {
    jobs = [job('succeeded', { done: 10, total: 10 }, { applied: 7 })]
    renderBell()
    await jobsLoaded()
    fireEvent.click(screen.getByRole('button', { name: 'Notifications' }))
    expect(screen.queryByText('Best album covers applied')).not.toBeInTheDocument()
  })
})

describe('A lyrics lookup in the bell', () => {
  const lookup = (status: string, progress: object, error: string | null = null) => ({
    id: 4, status, progress, stats: {}, error, created_at: '2026-11-25T08:00:00Z', finished_at: null,
  }) // prettier-ignore

  it('shows how far it has got and what it wrote, then how it ended', async () => {
    lyrics = lookup('running', { done: 400, total: 98840, looked_up: 300, written: 250 })
    const qc = renderBell()
    const bell = await screen.findByRole('button', { name: 'Notifications (a job is running)' })
    fireEvent.click(bell)
    expect(screen.getByText('Looking up lyrics…')).toBeInTheDocument()
    expect(screen.getByText('400 / 98,840')).toBeInTheDocument()
    expect(screen.getByText('250 files written so far')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open' })).toHaveAttribute('href', '/library/edit/lyrics')
    fireEvent.click(bell)

    lyrics = lookup('failed', { done: 500, total: 98840 }, 'Stopped. What it found is kept, and what it wrote stays written.')
    await qc.invalidateQueries()
    fireEvent.click(await screen.findByRole('button', { name: 'Notifications: 1 new' }))
    expect(screen.getByText('Lyrics lookup stopped')).toBeInTheDocument()
    expect(screen.getByText(/What it found is kept/)).toBeInTheDocument()
  })
})
