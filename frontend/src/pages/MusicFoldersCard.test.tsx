import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MusicFoldersCard } from './ServersPage'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let folders: { id: number; name: string; path: string; files: number; tag_editing: boolean }[]
let status: string
let asked: string[]

const library = () => ({
  folder: folders[0]?.path ?? null,
  folders,
  name: 'Your music',
  artists: 1,
  albums: 2,
  tracks: 6,
  cover_px: 1000,
  scan_status: status,
})

beforeEach(() => {
  folders = [{ id: 1, name: 'music', path: '/music', files: 6, tag_editing: true }]
  status = 'succeeded'
  asked = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: true, preferences: {} })
      if (input.method === 'GET') return json(url.pathname === '/api/own-library' ? library() : [])
      asked.push(`${input.method} ${url.pathname}`)
      if (input.method === 'POST' && url.pathname === '/api/own-library/folders') {
        const { path } = (await input.json()) as { path: string }
        if (path === '/music/inside') return json({ detail: 'That folder and /music are inside one another.' }, 422)
        folders = [...folders, { id: 2, name: 'more', path, files: 0, tag_editing: false }]
        return json(library(), 201)
      }
      if (input.method === 'PUT') {
        const { tag_editing } = (await input.json()) as { tag_editing: boolean }
        folders = folders.map((f) => (`${f.id}` === url.pathname.split('/').pop() ? { ...f, tag_editing } : f))
      }
      if (input.method === 'DELETE') folders = folders.filter((f) => `${f.id}` !== url.pathname.split('/').pop())
      return json(library())
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MusicFoldersCard />
    </QueryClientProvider>,
  )

it('adds a folder, reads one again and takes one out', async () => {
  show()
  expect(await screen.findByText('/music')).toBeTruthy()
  expect(screen.getByText('6 files')).toBeTruthy()
  // The only folder can't be taken out, and goes by the library's switch alone.
  expect(screen.queryByRole('button', { name: /read only|Allow changing/ })).toBeNull()
  expect(screen.queryByRole('button', { name: /Take .* out of the library/ })).toBeNull()

  const field = screen.getByLabelText('Another folder, as the worker sees it')
  const add = screen.getByRole('button', { name: 'Add folder' })
  expect(add).toBeDisabled()
  fireEvent.change(field, { target: { value: '/music/inside' } })
  fireEvent.click(add)
  expect(await screen.findByText('That folder and /music are inside one another.')).toBeTruthy()
  fireEvent.change(field, { target: { value: ' /more ' } })
  fireEvent.click(add)
  expect(await screen.findByText('/more')).toBeTruthy()
  expect(screen.getByText('6 files · the first')).toBeTruthy()
  expect((field as HTMLInputElement).value).toBe('')

  // A folder added is read only until it's allowed.
  expect(screen.getByText('0 files · read only')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Make /music read only' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Allow changing files in /more' }))
  expect(await screen.findByRole('button', { name: 'Make /more read only' })).toBeTruthy()
  expect(screen.getByText('0 files')).toBeTruthy()

  fireEvent.click(screen.getByRole('button', { name: 'Read /more again' }))
  fireEvent.click(screen.getByRole('button', { name: 'Take /more out of the library' }))
  const sure = await screen.findByRole('dialog', { name: 'Take /more out of the library?' })
  fireEvent.click(within(sure).getByRole('button', { name: 'Take it out' }))
  await vi.waitFor(() => expect(screen.queryByText('/more')).toBeNull())
  expect(asked).toEqual([
    'POST /api/own-library/folders',
    'POST /api/own-library/folders',
    'PUT /api/own-library/folders/2',
    'POST /api/own-library/folders/2/scan',
    'DELETE /api/own-library/folders/2',
  ])
})

it('waits while a folder is being read', async () => {
  status = 'running'
  show()
  expect(await screen.findByText(/A folder is being read/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Read /music again' })).toBeDisabled()
})
