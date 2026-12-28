import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { BackupPage } from './BackupPage'

const done = {
  id: 1,
  name: 'humpback-2026-12-28-1200-1.zip',
  folder: null,
  covers: true,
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
const fetchMock = vi.fn()
let sent: { method: string; path: string; body: unknown }[] = []

function renderWith(backups: object[], folders = [{ path: '/music', name: 'Music' }]) {
  sent = []
  fetchMock.mockImplementation(async (input: Request) => {
    const path = new URL(input.url).pathname
    if (input.method !== 'GET') sent.push({ method: input.method, path, body: input.method === 'POST' ? await input.clone().json() : null })
    if (input.method === 'DELETE') return new Response(null, { status: 204 })
    const body = path.endsWith('/sizes')
      ? { database: 1_000_000_000, files: 9_000_000_000, covers: 6_000_000_000 }
      : input.method === 'POST'
        ? { ...done, id: 2, status: 'queued' }
        : { backups, folders }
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
  fireEvent.click(screen.getByRole('switch', { name: 'Large album covers' }))
  expect(screen.getByText('About 4 GB')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: /Where to/ }))
  fireEvent.click(screen.getByRole('option', { name: 'Music folder' }))
  expect(screen.getByText('Kept in /music/.humpback-backup until you delete it.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Make a backup' }))
  await waitFor(() => expect(sent).toEqual([{ method: 'POST', path: '/api/admin/backups', body: { folder: '/music', covers: false } }]))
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
