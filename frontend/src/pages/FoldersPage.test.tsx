import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PicturesToDisk } from '../components/PicturesToDisk'
import { FoldersCard, PicturesCard } from './FoldersPage'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let folders: { id: number; name: string; path: string; files: number; tag_editing: boolean; waiting?: boolean }[]
let status: string
let asked: string[]
let said: Record<string, unknown>[]
let artistJpg: Record<string, unknown>
let coverJpg: Record<string, unknown>
let saving: boolean
let every: number
let unscanned: { id: number; folder: string | null; path: string; error: string }[]

const library = () => ({
  folder: folders[0]?.path ?? null,
  folders,
  name: 'Your music',
  artists: 1,
  albums: 2,
  tracks: folders.length ? 6 : 0,
  cover_px: 1000,
  artist_jpg: artistJpg,
  cover_jpg: coverJpg,
  scan_status: status,
  scan_every: every,
  picture_pick: pick,
  shuffle_every: shuffleEvery,
})
const folder = () => ({ enabled: saving, plex_prefix: '/music', local_prefix: '/music', checking: false })

let pick = 'popular'
let shuffleEvery = 'day'
let pickedAgain = 0

beforeEach(() => {
  pick = 'popular'
  shuffleEvery = 'day'
  pickedAgain = 0
  folders = [{ id: 1, name: 'music', path: '/music', files: 6, tag_editing: false }]
  status = 'succeeded'
  asked = []
  said = []
  artistJpg = {}
  coverJpg = {}
  saving = false
  every = 168
  unscanned = [
    { id: 11, folder: 'music', path: 'broken.flac', error: 'Not a music file Humpback can read.' },
    { id: 12, folder: 'music', path: 'Odd/also broken.mp3', error: 'The file is empty.' },
  ]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const last = url.pathname.split('/').pop()
      if (input.method === 'GET') {
        if (url.pathname === '/api/own-library') return json(library())
        if (url.pathname.endsWith('/artwork/folder')) return json(folder())
        if (url.pathname.endsWith('/files/errors')) return json({ count: unscanned.length, files: unscanned })
        if (url.pathname.endsWith('/files/summary'))
          return json({
            mapped: true,
            tag_editing: false,
            files: 6,
            matched: 6,
            errors: unscanned.length,
            active:
              status === 'running'
                ? {
                    id: 9,
                    status,
                    progress: { step: 'Music files', done: 800, total: 101284, folder: 1 },
                    stats: {},
                    error: null,
                    created_at: '2026-12-14T21:00:00Z',
                    finished_at: null,
                  }
                : null,
            last: null,
          })
        return json([])
      }
      asked.push(`${input.method} ${url.pathname}`)
      if (url.pathname.endsWith('/files/errors/ignore')) {
        const { ids } = (await input.json()) as { ids: number[] | null }
        unscanned = ids === null ? [] : unscanned.filter((f) => !ids.includes(f.id))
        return new Response(null, { status: 204 })
      }
      if (url.pathname.endsWith('/artwork/folder')) {
        saving = ((await input.json()) as { enabled: boolean }).enabled
        return json(folder())
      }
      if (url.pathname === '/api/own-library/album-covers') {
        coverJpg = { at: new Date().toISOString(), written: 2, same: 0, skipped: 5 }
        return json(library(), 202)
      }
      if (url.pathname === '/api/own-library/artist-pictures') {
        artistJpg = { at: new Date().toISOString(), written: 3, same: 4, skipped: 1 }
        return json(library(), 202)
      }
      if (input.method === 'POST' && url.pathname === '/api/own-library/folders') {
        const { path } = (await input.json()) as { path: string }
        if (path === '/music/inside') return json({ detail: 'That folder and /music are inside one another.' }, 422)
        folders = [...folders, { id: 2, name: 'more', path, files: 0, tag_editing: false, waiting: status === 'running' }]
        return json(library(), 201)
      }
      if (input.method === 'PUT' && url.pathname.includes('/folders/')) {
        const { first, ...given } = (await input.json()) as {
          tag_editing?: boolean
          scan_auto?: boolean
          quick_auto?: boolean
          new_music?: boolean
          name?: string
          first?: boolean
          tag_arrivals?: boolean
        }
        said.push(given)
        folders = folders.map((f) => (`${f.id}` === last ? { ...f, ...given } : f))
        if (first) folders = [...folders.filter((f) => `${f.id}` === last), ...folders.filter((f) => `${f.id}` !== last)]
      }
      if (url.pathname === '/api/own-library/picture-pick') {
        const said = (await input.json()) as { pick?: string; every?: string; again: boolean }
        pick = said.pick ?? pick
        shuffleEvery = said.every ?? shuffleEvery
        if (said.again) pickedAgain += 1
      }
      if (url.pathname === '/api/own-library/schedule') every = ((await input.json()) as { scan_every: number }).scan_every
      if (input.method === 'DELETE') folders = folders.filter((f) => `${f.id}` !== last)
      return json(library())
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = (card: 'folders' | 'pictures' | 'disk' = 'folders') =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      {card === 'folders' ? <FoldersCard libraryId={7} /> : card === 'pictures' ? <PicturesCard libraryId={7} /> : <PicturesToDisk />}
    </QueryClientProvider>,
  )

it('lists the folders, adds one, reads one again and takes one out', async () => {
  show()
  expect(await screen.findByText('/music')).toBeTruthy()
  expect(screen.getByText('6 files · read only')).toBeTruthy()
  expect(await screen.findByText(/2 files couldn’t be scanned/)).toBeTruthy()
  // The only folder can't be taken out.
  expect(screen.queryByRole('button', { name: /Take .* from the library/ })).toBeNull()

  // Another folder: asked for once "Add new folder" is pressed.
  expect(screen.queryByLabelText('The new folder, as the worker sees it')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Add new folder' }))
  const field = screen.getByLabelText('The new folder, as the worker sees it')
  const add = screen.getByRole('button', { name: 'Add' })
  expect(add).toBeDisabled()
  fireEvent.change(field, { target: { value: '/music/inside' } })
  fireEvent.click(add)
  expect(await screen.findByText('That folder and /music are inside one another.')).toBeTruthy()
  fireEvent.change(field, { target: { value: ' /more ' } })
  fireEvent.click(add)
  expect(await screen.findByText('/more')).toBeTruthy()
  expect(screen.getByText('6 files · the first · read only')).toBeTruthy()
  // (Added: the field goes until it's asked for again.)
  expect(screen.queryByLabelText('The new folder, as the worker sees it')).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: 'Scan /more again' }))
  fireEvent.click(screen.getByRole('button', { name: 'Re-scan all' }))
  fireEvent.click(screen.getByRole('button', { name: 'Remove /more from the library' }))
  const sure = await screen.findByRole('dialog', { name: 'Remove /more from the library?' })
  fireEvent.click(within(sure).getByRole('button', { name: 'Remove' }))
  await vi.waitFor(() => expect(screen.queryByText('/more')).toBeNull())
  expect(asked).toEqual([
    'POST /api/own-library/folders',
    'POST /api/own-library/folders',
    'POST /api/own-library/folders/2/scan',
    'POST /api/own-library/scan',
    'DELETE /api/own-library/folders/2',
  ])
})

it('adds another folder while the first is being read', async () => {
  status = 'running'
  show()
  // (With one folder, there's no need to say which is read.)
  expect(await screen.findByText(/^Scanning…/)).toBeTruthy()
  // (Re-scanning waits, adding another doesn't: its scan follows.)
  expect(screen.getByRole('button', { name: 'Scan /music again' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Add new folder' }))
  fireEvent.change(screen.getByLabelText('The new folder, as the worker sees it'), { target: { value: '/more' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText('/more')).toBeTruthy()
  expect(asked).toEqual(['POST /api/own-library/folders'])
  // Which is being read, and which waits.
  expect(screen.getByText(/^Scanning/)).toHaveTextContent(/^Scanning \/music… 800 \/ 101,284$/)
  expect(screen.getByText('6 files · the first · read only · being scanned')).toBeTruthy()
  expect(screen.getByText('0 files · read only · waiting to be scanned')).toBeTruthy()
})

it('allows changing a folder’s files from its settings', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Settings for /music' }))
  const settings = await screen.findByRole('dialog', { name: 'Settings for /music' })
  const allow = within(settings).getByRole('switch', { name: /Allow changing files/ })
  expect(allow).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(allow)
  await vi.waitFor(() =>
    expect(within(settings).getByRole('switch', { name: /Allow changing files/ })).toHaveAttribute('aria-checked', 'true'),
  )
  expect(screen.getByText('6 files · files can be changed')).toBeTruthy()
  expect(asked).toEqual(['PUT /api/own-library/folders/1'])
})

it('tags a folder’s new arrivals once changing its files is allowed', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Settings for /music' }))
  const settings = await screen.findByRole('dialog', { name: 'Settings for /music' })
  const arrivals = () => within(settings).getByRole('switch', { name: /Tag new arrivals/ })
  expect(arrivals()).toBeDisabled()
  fireEvent.click(within(settings).getByRole('switch', { name: /Allow changing files/ }))
  await vi.waitFor(() => expect(arrivals()).toBeEnabled())
  expect(arrivals()).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(arrivals())
  await vi.waitFor(() => expect(arrivals()).toHaveAttribute('aria-checked', 'true'))
  expect(said).toContainEqual({ tag_arrivals: true })
})

it('scans a folder automatically once that’s on, as often as is chosen', async () => {
  show()
  // (With no folder re-scanned there's nothing to choose.)
  expect(await screen.findByText(/No folder has re-scans on/)).toBeTruthy()
  expect(screen.getByRole('button', { name: /^How often folders are re-scanned/ })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Settings for /music' }))
  const settings = await screen.findByRole('dialog', { name: 'Settings for /music' })
  fireEvent.click(within(settings).getByRole('switch', { name: /^Re-scans/ }))
  expect(await screen.findByText('6 files · read only · re-scans')).toBeTruthy()
  // Quick scans are a switch of their own.
  expect(within(settings).getByRole('switch', { name: /^Quick scans/ })).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(within(settings).getByRole('switch', { name: /^Quick scans/ }))
  expect(await screen.findByText('6 files · read only · quick scans and re-scans')).toBeTruthy()
  fireEvent.click(within(settings).getByRole('switch', { name: /^Re-scans/ }))
  expect(await screen.findByText('6 files · read only · quick scans')).toBeTruthy()
  expect(screen.getByText(/No folder has re-scans on/)).toBeTruthy()
  fireEvent.click(within(settings).getByRole('switch', { name: /^Re-scans/ }))
  await screen.findByText('6 files · read only · quick scans and re-scans')
  fireEvent.keyDown(settings, { key: 'Escape' })
  const how = screen.getByRole('button', { name: /^How often folders are re-scanned/ })
  expect(how).toHaveTextContent('Weekly')
  fireEvent.click(how)
  fireEvent.click(screen.getByRole('option', { name: 'Monthly' }))
  await vi.waitFor(() => expect(screen.getByRole('button', { name: /^How often folders are re-scanned/ })).toHaveTextContent('Monthly'))
  expect(asked).toEqual([...Array<string>(4).fill('PUT /api/own-library/folders/1'), 'PUT /api/own-library/schedule'])
})

it('turns the actions on import off for a folder', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Settings for /music' }))
  const settings = await screen.findByRole('dialog', { name: 'Settings for /music' })
  const actions = within(settings).getByRole('switch', { name: /Actions on import/ })
  expect(actions).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(actions)
  await vi.waitFor(() =>
    expect(within(settings).getByRole('switch', { name: /Actions on import/ })).toHaveAttribute('aria-checked', 'false'),
  )
  expect(asked).toEqual(['PUT /api/own-library/folders/1'])
})

it('names a folder and puts it first', async () => {
  folders = [...folders, { id: 2, name: 'more', path: '/music2', files: 3, tag_editing: false }]
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Settings for /music2' }))
  let settings = await screen.findByRole('dialog', { name: 'Settings for /music2' })
  fireEvent.change(within(settings).getByRole('textbox', { name: 'Name' }), { target: { value: 'Vinyl rips' } })
  fireEvent.click(within(settings).getByRole('button', { name: 'Save' }))
  expect(await screen.findByText('Vinyl rips')).toBeTruthy()
  settings = await screen.findByRole('dialog', { name: 'Settings for /music2' })
  fireEvent.click(within(settings).getByRole('button', { name: 'Put first' }))
  await vi.waitFor(() => expect(asked).toEqual(['PUT /api/own-library/folders/2', 'PUT /api/own-library/folders/2']))
  // (Now the first: there's nothing to put it before.)
  await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Put first' })).toBeNull())
  // (The first folder's own settings never offer it.)
  fireEvent.keyDown(settings, { key: 'Escape' })
})

it('asks for the first folder when there is none', async () => {
  folders = []
  show()
  fireEvent.change(await screen.findByLabelText('The music folder, as the worker sees it'), { target: { value: '/music' } })
  fireEvent.click(screen.getByRole('button', { name: 'Scan the folder' }))
  await vi.waitFor(() => expect(asked).toEqual(['PUT /api/own-library']))
})

it('waits while a folder is being read', async () => {
  status = 'running'
  show()
  expect(await screen.findByRole('progressbar', { name: 'Scanning the music' })).toBeTruthy()
  expect(screen.getByText(/Scanning…/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Scan /music again' })).toBeDisabled()
})

it('saves chosen pictures as artist.jpg', async () => {
  show('pictures')
  expect(await screen.findByText('Album artwork max size')).toBeTruthy()
  const save = await screen.findByRole('switch', { name: /Save chosen pictures as artist.jpg/ })
  await vi.waitFor(() => expect(save).not.toBeDisabled())
  fireEvent.click(save)
  await vi.waitFor(() => expect(save).toHaveAttribute('aria-checked', 'true'))
  expect(screen.queryByRole('button', { name: 'Write now' })).toBeNull()
  // How headers nobody here chose are picked.
  fireEvent.click(screen.getByRole('button', { name: /Pictures from other Humpbacks.*Most popular/ }))
  fireEvent.click(await screen.findByRole('option', { name: 'Shuffle' }))
  await vi.waitFor(() => expect(screen.getByRole('button', { name: /Pictures from other Humpbacks.*Shuffle/ })).toBeTruthy())
  expect(asked).toEqual(['PUT /api/libraries/7/artwork/folder', 'PUT /api/own-library/picture-pick'])
  // Shuffle: how often, and pick again now.
  fireEvent.click(screen.getByRole('button', { name: /How often to shuffle/ }))
  fireEvent.click(await screen.findByRole('option', { name: 'Weekly' }))
  await vi.waitFor(() => expect(shuffleEvery).toBe('week'))
  fireEvent.click(screen.getByRole('button', { name: 'Choose every picture again' }))
  await vi.waitFor(() => expect(pickedAgain).toBe(1))
})

it('calls the pictures imported from Plex Humpback’s: they’re kept here now', async () => {
  show('pictures')
  fireEvent.click(await screen.findByRole('button', { name: /Artists’ pictures.*The music folder’s/ }))
  expect(await screen.findByRole('option', { name: 'Humpback’s' })).toBeTruthy()
  expect(screen.queryByRole('option', { name: 'Plex’s' })).toBeNull()
})

it('writes the current pictures to disk', async () => {
  show('disk')
  fireEvent.click(await screen.findByRole('button', { name: 'Write now' }))
  expect(await screen.findByText(/3 written, 4 already there, 1 skipped/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Write covers now' }))
  expect(await screen.findByText(/2 written, 0 already there, 5 skipped/)).toBeTruthy()
  expect(asked).toEqual(['POST /api/own-library/artist-pictures', 'POST /api/own-library/album-covers'])
})

it('shows the files that couldn’t be scanned, and why, and ignores them', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: '2 files couldn’t be scanned.' }))
  const dialog = await screen.findByRole('dialog', { name: 'Files that couldn’t be scanned' })
  expect(await within(dialog).findByText('Odd/also broken.mp3')).toBeTruthy()
  expect(within(dialog).getByText('music · The file is empty.')).toBeTruthy()

  // One: it goes from the list and the count.
  fireEvent.click(within(dialog).getByRole('button', { name: 'Ignore broken.flac' }))
  await vi.waitFor(() => expect(within(dialog).queryByText('broken.flac')).toBeNull())
  expect(await screen.findByRole('button', { name: '1 file couldn’t be scanned.' })).toBeTruthy()
  expect(asked).toContain('POST /api/libraries/7/files/errors/ignore')
  // (Ignore all is for more than one.)
  expect(within(dialog).queryByRole('button', { name: 'Ignore all' })).toBeNull()

  // The last: the dialog closes, and the warning goes.
  fireEvent.click(within(dialog).getByRole('button', { name: 'Ignore Odd/also broken.mp3' }))
  await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  await vi.waitFor(() => expect(screen.queryByText(/couldn’t be scanned/)).toBeNull())
})

it('ignores every file at once', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: '2 files couldn’t be scanned.' }))
  const dialog = await screen.findByRole('dialog', { name: 'Files that couldn’t be scanned' })
  fireEvent.click(await within(dialog).findByRole('button', { name: 'Ignore all' }))
  await vi.waitFor(() => expect(unscanned).toEqual([]))
  await vi.waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
})
