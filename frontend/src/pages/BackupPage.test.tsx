import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { BackupPage } from './BackupPage'

const done = {
  id: 1,
  name: 'humpback-2026-12-28-1200-1.zip',
  folder: null,
  covers: true,
  sonic: false,
  scheduled: false,
  status: 'done',
  step: 'check',
  done: 10,
  total: 10,
  size: 2_000_000_000,
  error: null,
  created_at: '2026-12-28T12:00:00Z',
  finished_at: '2026-12-28T12:05:00Z',
  kept_until: '2026-12-29T12:05:00Z',
}
const schedule = { on: false, every: 'week', weekday: 6, hour: 4, tz: 'UTC', folder: null, covers: true, sonic: false, keep: 4 }
const fetchMock = vi.fn()
let sent: { method: string; path: string; body: unknown }[] = []

function renderWith(backups: object[], folders = [{ path: '/music', name: 'Music' }]) {
  sent = []
  fetchMock.mockImplementation(async (input: Request) => {
    const path = new URL(input.url).pathname
    if (input.method !== 'GET')
      sent.push({ method: input.method, path, body: input.method === 'DELETE' ? null : await input.clone().json() })
    if (input.method === 'DELETE') return new Response(null, { status: 204 })
    const body = path.endsWith('/sizes')
      ? { database: 1_000_000_000, files: 9_000_000_000, covers: 6_000_000_000, sonic: 5_000_000_000 }
      : path.endsWith('/schedule')
        ? sent.at(-1)!.body
        : input.method === 'POST'
          ? { ...done, id: 2, status: 'queued' }
          : { backups, folders, schedule }
    return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <BackupPage />
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

it('makes one in the music folder, without the large covers', async () => {
  renderWith([])
  expect(await screen.findByText('About 10 GB')).toBeInTheDocument()
  expect(screen.getByText('None yet.')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('switch', { name: 'Large album covers' })[0])
  expect(screen.getByText('About 4 GB')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('switch', { name: 'Sonic analysis' })[0])
  expect(screen.getByText('About 9 GB')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: /Where to/ }))
  fireEvent.click(screen.getByRole('option', { name: 'Music folder' }))
  expect(screen.getByText('Kept in /music/.humpback-backup until you delete it.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Make a backup' }))
  await waitFor(() =>
    expect(sent).toEqual([{ method: 'POST', path: '/api/admin/backups', body: { folder: '/music', covers: false, sonic: true } }]),
  )
})

it('offers one to download, and asks before deleting it', async () => {
  renderWith([done, { ...done, id: 3, folder: '/music/.humpback-backup', kept_until: null }])
  const links = await screen.findAllByRole('link', { name: 'Download' })
  expect(links.map((l) => l.getAttribute('href'))).toEqual(['/api/admin/backups/1/download'])
  expect(screen.getByText('/music/.humpback-backup/humpback-2026-12-28-1200-1.zip')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('button', { name: 'Delete' })[0])
  expect(sent).toEqual([])
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
  await waitFor(() => expect(sent).toMatchObject([{ method: 'DELETE', path: '/api/admin/backups/1' }]))
})

it('shows how far one is, lets it be stopped, and says why one failed', async () => {
  renderWith([
    { ...done, id: 5, status: 'running', step: 'files', done: 3, total: 12, size: null, kept_until: null },
    { ...done, id: 4, status: 'failed', size: null, kept_until: null, error: 'There isn’t enough free space there for the backup.' },
  ])
  expect(await screen.findByRole('progressbar', { name: 'Copying files' })).toHaveAttribute('aria-valuenow', '3')
  expect(screen.getByText('There isn’t enough free space there for the backup.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Make a backup' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
  await waitFor(() => expect(sent).toMatchObject([{ method: 'DELETE', path: '/api/admin/backups/5' }]))
})

it('makes them on a schedule, in the music folder', async () => {
  renderWith([])
  const on = await screen.findByRole('switch', { name: 'Back up on a schedule' })
  fireEvent.click(on)
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  await waitFor(() =>
    expect(sent).toEqual([{ method: 'PUT', path: '/api/admin/backups/schedule', body: { ...schedule, on: true, tz, folder: '/music' } }]),
  )
  await waitFor(() => expect(on).toBeChecked())
  fireEvent.click(screen.getByRole('button', { name: /How many to keep/ }))
  fireEvent.click(screen.getByRole('option', { name: 'Keep the latest 8' }))
  await waitFor(() => expect(sent.at(-1)?.body).toMatchObject({ on: true, keep: 8, folder: '/music' }))
})

it('says what a scheduled one added, and what goes with it', async () => {
  renderWith([{ ...done, size: 3_000_000, scheduled: true, folder: '/music/.humpback-backup', kept_until: null }])
  expect(await screen.findByText('3 MB added · scheduled')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
  expect(screen.getByText('It’s deleted from /music/.humpback-backup, with the files no other backup needs.')).toBeInTheDocument()
})

it('has no schedule to set without a music folder', async () => {
  renderWith([], [])
  expect(await screen.findByRole('switch', { name: 'Back up on a schedule' })).toBeDisabled()
  expect(screen.getByText(/Add a music folder first/)).toBeInTheDocument()
})
