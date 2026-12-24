import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { ArtworkPage } from './ArtworkPage'
import { LogoPackExport, LogoPackImport } from '../components/LogoPacks'
import { HistoryExportCard, LibraryExportCard } from './ExportPage'

const radiohead = { item_key: 100, title: 'Radiohead', thumb: null, status: 'none', source: null, applied_at: null, has_mbid: true }
const portishead = { ...radiohead, item_key: 101, title: 'Portishead' }
const sigur = { ...radiohead, item_key: 102, title: 'Sigur Rós' }
let owner = true
let locked = false
let plugins: unknown[] = []
let fetchMock: ReturnType<typeof vi.fn<(input: Request | string, init?: RequestInit) => Promise<Response>>>

beforeEach(() => {
  owner = true
  locked = false
  plugins = []
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:preview', revokeObjectURL: () => undefined }))
  fetchMock = vi.fn<(input: Request | string, init?: RequestInit) => Promise<Response>>(async (input) => {
    const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    switch (url.pathname) {
      case '/api/auth/me':
        return json({ id: 1, username: 'owner', email: null, thumb_url: null, is_admin: true })
      case '/api/libraries':
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: owner,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
          },
        ])
      case '/api/libraries/1/sync':
        return json({
          active: null,
          last: null,
          last_sync_at: null,
          counts: { artists: 1, albums: 1, tracks: 2, rated_tracks: 0, plays: 0 },
        })
      case '/api/libraries/1/artwork/artists':
        return json({ items: [{ ...radiohead, locked, picked: !locked }, portishead, sigur], total: 3, counts: { none: 3 } })
      case '/api/own-library':
        return json({ picture_pick: 'random' })
      case '/api/libraries/1/artwork/artists/100/pick-again':
        return json({ ...radiohead, picked: true })
      case '/api/libraries/1/artwork/artists/100/chosen':
        locked = false
        return json({ ...radiohead, locked: false })
      case '/api/libraries/1/artwork/artists/100/versions':
        return json({
          versions: [
            { id: 8, source: 'fanart', by: 'owner', at: '2026-12-13T10:00:00Z', transform: null, kept: true },
            { id: 7, source: 'upload', by: 'owner', at: '2026-12-01T10:00:00Z', transform: null, kept: true },
          ],
          current: 8,
        })
      case '/api/libraries/1/artwork/artists/100/versions/7/use':
        return json({ ...radiohead, locked: true })
      case '/api/artwork/fonts':
        return json([{ name: 'Sans serif', fonts: ['Anton', 'Oswald'] }])
      case '/api/libraries/1/artwork/jobs/text':
      case '/api/libraries/1/artwork/jobs/fanart':
        return json(
          {
            id: 6,
            kind: url.pathname.endsWith('text') ? 'text' : 'fanart',
            status: 'queued',
            progress: {},
            stats: {},
            error: null,
            created_at: '2026-11-28T00:00:00Z',
            finished_at: null,
            download: null,
          },
          201,
        )
      case '/api/about/plugins':
        return json(plugins)
      case '/api/libraries/1/artwork/artists/100/plugins/example-logos':
        return json({
          candidates: [{ token: 'tok-p', thumb: '/thumb/p', label: 'From Example', likes: null, width: 800, height: 310, up_to: null }],
          note: null,
        })
      case '/api/libraries/1/artwork/artists/100/candidates':
        return json({
          candidates: [
            {
              token: 'tok-1',
              thumb: '/api/libraries/1/artwork/image?t=tok-1',
              label: 'HD logo · 30 likes',
              likes: 30,
              width: null,
              height: null,
            },
            {
              token: 'tok-2',
              thumb: '/api/libraries/1/artwork/image?t=tok-2',
              label: 'SD logo · 2 likes',
              likes: 2,
              width: null,
              height: null,
              servers: 3,
              transform: {
                fit: true,
                zoom: 1,
                contrast: 1,
                invert: true,
                greyscale: false,
                white: false,
                tint: null,
                background: '#000000',
              },
            },
          ],
          note: null,
        })
      case '/api/libraries/1/artwork/artists/100/preview':
        return new Response(new Blob(['jpeg']), { headers: { 'content-type': 'image/jpeg' } })
      case '/api/libraries/1/artwork/artists/bulk-status':
        return json({ changed: 1 })
      case '/api/libraries/1/artwork/artists/100/status':
        return new Response(null, { status: 204 })
      case '/api/libraries/1/artwork/jobs':
        return json([])
      case '/api/libraries/1/artwork/imports':
        return json({
          import_id: 'abc',
          matched: 1,
          total: 2,
          entries: [
            {
              index: 0,
              artist_name: 'Radiohead',
              mbid: 'x',
              image: '/img/0',
              match: { item_key: 100, title: 'Radiohead', thumb: null, status: 'none' },
              matched_by: 'mbid',
            },
            { index: 1, artist_name: 'Unknown Band', mbid: null, image: '/img/1', match: null, matched_by: null },
          ],
        })
      case '/api/libraries/1/artwork/imports/abc/apply':
        return json({
          id: 5,
          kind: 'import',
          status: 'queued',
          progress: {},
          stats: {},
          error: null,
          created_at: '2026-11-19T00:00:00Z',
          finished_at: null,
          download: null,
        })
      case '/api/libraries/1/artwork/folder':
        return json({ enabled: false, plex_prefix: null, local_prefix: null, plex_root: '/music', example: null })
      case '/api/libraries/1/artwork/artists/100/apply':
        return json({ ...radiohead, status: 'done', source: 'fanart', applied_at: '2026-11-18T12:00:00Z' })
      default:
        return json({ detail: 'Not found' }, 404)
    }
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderPage(page: ReactNode = <ArtworkPage />) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{page}</MemoryRouter>
    </QueryClientProvider>,
  )
}

function bodiesFor(path: string) {
  return fetchMock.mock.calls
    .filter(([input]) => new URL(typeof input === 'string' ? input : input.url, 'http://localhost').pathname === path)
    .map(([input, init]) => (typeof input === 'string' ? JSON.parse(String(init?.body)) : null))
}

describe('ArtworkPage', () => {
  it('picks a fanart.tv logo, previews it and saves it to Plex', async () => {
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: 'Radiohead' }))
    fireEvent.click(await screen.findByRole('button', { name: 'HD logo · 30 likes' }))
    expect(await screen.findByAltText('New image for Radiohead')).toHaveAttribute('src', 'blob:preview')
    expect(bodiesFor('/api/libraries/1/artwork/artists/100/preview')[0]).toEqual({
      source: { kind: 'candidate', token: 'tok-1' },
      transform: expect.objectContaining({ fit: true, invert: false }),
    })

    fireEvent.click(screen.getByRole('checkbox', { name: 'Invert' }))
    await vi.waitFor(() => expect(bodiesFor('/api/libraries/1/artwork/artists/100/preview').at(-1)?.transform.invert).toBe(true))

    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Saved.')).toBeInTheDocument()
  })

  it('has a tab for each logo plugin that’s on, after the search', async () => {
    plugins = [
      { id: 'example-logos', source: 'plugin:example-logos', name: 'Example Logos', kind: 'picture', pictures: 'logo', attribution: 'Logos from Example', homepage: null },
    ] // prettier-ignore
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: 'Radiohead' }))
    fireEvent.click(await screen.findByRole('tab', { name: 'Example Logos' }))
    expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual([
      'fanart.tv',
      'Search',
      'Example Logos',
      'Upload',
      'Text',
      'Previous versions',
    ])
    expect(await screen.findByText('From Example · 800×310')).toBeInTheDocument()
  })

  it('offers popular logos with their recipe, unlocks, and uses a picture made before', async () => {
    locked = true
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: 'Radiohead' }))
    fireEvent.click(await screen.findByRole('button', { name: 'SD logo · 2 likes, created on 3 other servers' }))
    await vi.waitFor(() => expect(screen.getByRole('checkbox', { name: 'Invert' })).toBeChecked())

    fireEvent.click(screen.getByRole('tab', { name: 'Previous versions' }))
    expect(await screen.findByRole('button', { name: /Created .*, by owner, now/ })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: /^Created .*, by owner$/ }))
    await vi.waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => String(typeof input === 'string' ? input : input.url).endsWith('/versions/7/use')),
      ).toBe(true),
    )

    fireEvent.click(screen.getByRole('button', { name: 'Unlock the picture' }))
    expect(await screen.findByText(/Not locked: chosen automatically/)).toBeInTheDocument()
    // Random popular: another, at random.
    fireEvent.click(await screen.findByRole('button', { name: 'Choose another' }))
    await vi.waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([input]) => String(typeof input === 'string' ? input : input.url).endsWith('/artists/100/pick-again')),
      ).toBe(true),
    )
  })

  it('exports the library and history, and previews a logo pack and applies the matched artists (Export / import)', async () => {
    renderPage(<LibraryExportCard />)
    expect(await screen.findByRole('link', { name: 'Tracks (CSV)' })).toHaveAttribute('href', '/api/libraries/1/export/tracks.csv')
    cleanup()
    renderPage(<HistoryExportCard />)
    expect(await screen.findByRole('link', { name: 'Download all scrobbles' })).toHaveAttribute('href', '/api/listens/export.jsonl')
    cleanup()
    renderPage(
      <>
        <LogoPackImport libraryId={1} />
        <LogoPackExport libraryId={1} />
      </>,
    )
    const input = await screen.findByLabelText('Import a pack (.zip)')
    fireEvent.change(input, { target: { files: [new File(['zip'], 'pack.zip', { type: 'application/zip' })] } })
    expect(await screen.findByText(/1 of 2 match your artists/)).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: 'Import Radiohead' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Import Unknown Band' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Apply 1' }))
    await vi.waitFor(async () => {
      const call = fetchMock.mock.calls.find(([input]) => typeof input !== 'string' && input.url.endsWith('/imports/abc/apply'))
      expect(call).toBeTruthy()
      expect(await (call![0] as Request).clone().json()).toEqual({ items: [{ index: 0, item_key: 100 }] })
    })
  })

  it('gives the ticked (or listed) artists text logos, a random pick of fonts and colours', async () => {
    renderPage()
    // Shift-click: a range.
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Choose Radiohead' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Choose Portishead' }), { shiftKey: true })
    fireEvent.click(screen.getByRole('button', { name: /Logos for the 2 ticked artists/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Text logos' }))
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Anton' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Oswald' }))
    expect(screen.getByText(/Each artist gets a random pick/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Apply to 2' }))
    const sent = async () =>
      Promise.all(
        fetchMock.mock.calls
          .map(([input]) => input)
          .filter(
            (input): input is Request => typeof input !== 'string' && new URL(input.url).pathname === '/api/libraries/1/artwork/jobs/text',
          )
          .map((r) => r.clone().json()),
      )
    await vi.waitFor(async () =>
      expect(await sent()).toEqual([
        { item_keys: [100, 101], status: 'all', q: null, fonts: ['Anton', 'Oswald'], colours: ['#ffffff'], case: 'none' },
      ]),
    )
    // Started: the ticks are cleared, so the button is for every artist listed again.
    expect(await screen.findByRole('button', { name: /Logos for the 3 listed artists/ })).toBeInTheDocument()
  })

  it('cycles an artist’s status from its dot', async () => {
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: 'Radiohead: To do. Change to Done' }))
    await vi.waitFor(async () => {
      const call = fetchMock.mock.calls.find(([input]) => typeof input !== 'string' && input.url.endsWith('/artists/100/status'))
      expect(await (call![0] as Request).clone().json()).toEqual({ status: 'done' })
    })
  })

  it('marks every “To do” artist as Custom after asking', async () => {
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: 'Custom' }))
    expect(screen.getByText(/Mark all 3 "To do" artists as Custom\?/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Mark 3 as Custom' }))
    expect(await screen.findByText('Marked 1 artist as Custom.')).toBeInTheDocument()
    const call = fetchMock.mock.calls.find(([input]) => typeof input !== 'string' && input.url.endsWith('/artists/bulk-status'))
    expect(await (call![0] as Request).clone().json()).toEqual({ status: 'custom' })
  })

  it('tells people who don’t own the server', async () => {
    owner = false
    renderPage()
    expect(await screen.findByText(/Only the owner of Home can change artist pictures/)).toBeInTheDocument()
  })
})
