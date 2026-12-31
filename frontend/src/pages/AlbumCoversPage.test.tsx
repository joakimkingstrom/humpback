import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AlbumCovers } from './AlbumCoversPage'

const dummy = {
  item_key: 202,
  title: 'Dummy',
  artist: 'Portishead',
  year: 1994,
  thumb: null,
  width: null,
  height: null,
  state: 'missing',
  kept: false,
  source: null,
  applied_at: null,
}
const oknotok = {
  item_key: 201,
  title: 'OK Computer OKNOTOK',
  artist: 'Radiohead',
  year: 2017,
  thumb: '/library/metadata/201/thumb/1',
  width: 300,
  height: 300,
  state: 'low',
  kept: false,
  source: null,
  applied_at: null,
}
const counts = { missing: 1, low: 1, ok: 2, unchecked: 0, kept: 0 }

let jobs: unknown[] = []
let prefs: Record<string, unknown> = {}
let usable: string[] = []
let plugins: unknown[] = []
let fetchMock: ReturnType<typeof vi.fn<(input: Request | string, init?: RequestInit) => Promise<Response>>>
const requests = (path: string) =>
  fetchMock.mock.calls.filter(([input]) => new URL(typeof input === 'string' ? input : input.url, 'http://localhost').pathname === path)

beforeEach(() => {
  localStorage.clear() // the threshold and sort chosen are kept between visits
  jobs = []
  plugins = []
  usable = ['deezer', 'itunes', 'coverartarchive', 'tidal', 'fanart', 'search']
  prefs = {
    accent: null,
    skip_threshold: 80,
    phone_start: 'rate',
    cover_source: 'deezer',
    best_cover_sources: ['deezer', 'itunes', 'tidal', 'coverartarchive'],
  }
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:cover', revokeObjectURL: () => undefined }))
  fetchMock = vi.fn(async (input: Request | string) => {
    const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    switch (url.pathname) {
      case '/api/libraries/1/artwork/albums':
        return json({ items: url.searchParams.get('show') === 'low' ? [oknotok] : [dummy, oknotok], total: 2, counts })
      case '/api/libraries/1/artwork/albums/201/candidates':
        return json({
          candidates: url.searchParams.get('source') === 'deezer'
            ? [{ token: 'tok-deezer', thumb: '/thumb/1', label: 'OK Computer OKNOTOK 1997 2017 · Radiohead', likes: null, width: 1000, height: 1000, up_to: null }]
            : [{ token: 'tok-itunes', thumb: '/thumb/2', label: 'OKNOTOK · Radiohead', likes: null, width: null, height: null, up_to: 3000 }],
          note: null,
        }) // prettier-ignore
      case '/api/libraries/1/artwork/albums/201/preview':
        return new Response(new Blob(['jpeg']), {
          headers: { 'content-type': 'image/jpeg', 'x-image-width': '1000', 'x-image-height': '1000' },
        })
      case '/api/libraries/1/artwork/albums/sources':
        return json({ sources: usable })
      case '/api/about/plugins':
        return json(plugins)
      case '/api/libraries/1/artwork/albums/201/plugins/example-covers':
        return json({
          candidates: [{ token: 'tok-plugin', thumb: '/thumb/3', label: null, likes: null, width: 1400, height: 1400, up_to: null }],
          note: null,
        })
      case '/api/auth/me':
        if ((input as Request).method === 'PUT')
          return json({ id: 1, username: 'joakim', preferences: await (input as Request).clone().json() })
        return json({ id: 1, username: 'joakim', email: null, thumb_url: null, is_admin: true, preferences: { ...prefs } })
      case '/api/auth/me/preferences':
        return json({
          id: 1,
          username: 'joakim',
          email: null,
          thumb_url: null,
          is_admin: true,
          preferences: await (input as Request).clone().json(),
        })
      case '/api/libraries/1/artwork/albums/201/best':
        return json({
          outcome: 'applied',
          cover: { ...oknotok, width: 1400, height: 1400, state: 'ok', source: 'itunes' },
          source: 'itunes',
          width: 1400,
          height: 1400,
          problems: [],
        })
      case '/api/libraries/1/artwork/albums/202/best':
        return json({ outcome: 'not_found', cover: null, source: null, width: null, height: null, problems: [] })
      case '/api/libraries/1/artwork/albums/best':
        jobs = [
          {
            id: 7,
            kind: 'covers',
            status: 'running',
            progress: { done: 1, total: 2 },
            stats: {},
            error: null,
            created_at: '2026-11-21T12:00:00Z',
            finished_at: null,
          },
        ]
        return json(jobs[0], 201)
      case '/api/libraries/1/artwork/jobs':
        return json(jobs)
      case '/api/libraries/1/artwork/albums/201/apply':
        return json({ ...oknotok, width: 1000, height: 1000, state: 'ok', source: 'deezer', applied_at: '2026-11-21T12:00:00Z' })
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

describe('Album covers', () => {
  it('lists the covers most in need, finds a better one and saves it to Plex', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumCovers libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const list = await screen.findByRole('list', { name: 'Albums' })
    expect(
      within(list)
        .getAllByRole('button')
        .map((b) => b.textContent),
    ).toEqual([
      'DDummyPortishead · 1994No cover', // (D: the letter shown where there's no image)
      'OK Computer OKNOTOKRadiohead · 2017300×300',
    ])
    expect(screen.getByRole('button', { name: /Needs a better one 2/ })).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(screen.getByRole('button', { name: /Low resolution 1/ }))
    await vi.waitFor(() => expect((requests('/api/libraries/1/artwork/albums').at(-1)![0] as Request).url).toContain('show=low'))

    // Deezer first: a 1000 px cover; iTunes says how big it can be.
    fireEvent.click(await screen.findByRole('button', { name: /OK Computer OKNOTOK/ }))
    const found = await screen.findByRole('list', { name: 'Covers found' })
    expect(found).toHaveTextContent('1000×1000')
    fireEvent.click(screen.getByRole('tab', { name: 'iTunes' }))
    expect(await screen.findByText('up to 3000 px')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Deezer' }))
    fireEvent.click(await within(await screen.findByRole('list', { name: 'Covers found' })).findByRole('button'))
    const caption = (text: string) => (_: string, el: Element | null) => el?.tagName === 'FIGCAPTION' && el.textContent === text
    expect(await screen.findByText(caption('New · 1000×1000'))).toBeInTheDocument()
    expect(screen.getByText(caption('Now · 300×300'))).toBeInTheDocument()
    expect(screen.getByText('· 1000×1000')).not.toHaveClass('text-ok') // green from 1500 px

    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Saved.')).toBeInTheDocument()
    const [request] = requests('/api/libraries/1/artwork/albums/201/apply').at(-1)!
    expect(await (request as Request).clone().json()).toEqual({ source: { kind: 'candidate', token: 'tok-deezer' }, square: false })
  })

  it('applies the best match to one album, or to every album listed', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumCovers libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    // One album: found on iTunes at 1400 px and saved.
    fireEvent.click(await screen.findByRole('button', { name: /OK Computer OKNOTOK/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Apply best match' }))
    expect(await screen.findByText('Saved the best match (iTunes, 1400×1400).')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Dummy/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Apply best match' }))
    expect(await screen.findByText(/No match found: nothing on Deezer, iTunes, Tidal, or the Cover Art Archive/)).toBeInTheDocument()

    // Every album listed, in the background.
    fireEvent.click(screen.getByRole('button', { name: 'Apply best matches' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply to 2' }))
    expect(await screen.findByText('Applying best matches…')).toBeInTheDocument()
    expect(screen.getByText('1 / 2')).toBeInTheDocument()
    const [started] = requests('/api/libraries/1/artwork/albums/best')
    expect(await (started[0] as Request).clone().json()).toEqual({
      show: 'needs',
      low_px: 600,
      sources: ['deezer', 'itunes', 'tidal', 'coverartarchive'],
      item_keys: null,
    })
  })

  it('applies the best match to the ticked albums, and upgrades the fine ones', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumCovers libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    // Shift-click: a range.
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Choose Dummy' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Choose OK Computer OKNOTOK' }), { shiftKey: true })
    fireEvent.click(screen.getByRole('button', { name: 'Apply best match to 2 ticked' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply to 2' }))
    await vi.waitFor(() => expect(requests('/api/libraries/1/artwork/albums/best')).toHaveLength(1))
    const [ticked] = requests('/api/libraries/1/artwork/albums/best')
    expect(await (ticked[0] as Request).clone().json()).toMatchObject({ item_keys: [202, 201] })
    expect(await screen.findByText('Applying best matches…')).toBeInTheDocument()

    // Fine covers: an upgrade, where a bigger one is found.
    jobs = []
    fireEvent.click(screen.getByRole('button', { name: /^Fine/ }))
    expect(await screen.findByRole('button', { name: 'Upgrade to the biggest found' })).toBeInTheDocument()
  })

  it('opens albums on the source chosen, and remembers the sources for best matches', async () => {
    prefs.cover_source = 'itunes'
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumCovers libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await vi.waitFor(() => expect(requests('/api/auth/me')).not.toHaveLength(0))
    fireEvent.click(await screen.findByRole('button', { name: /OK Computer OKNOTOK/ }))
    expect(await screen.findByRole('tab', { name: 'iTunes', selected: true })).toBeInTheDocument()
    expect(screen.getByLabelText('Default source')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Cover Art Archive' }))
    fireEvent.click(screen.getByRole('button', { name: 'Set Cover Art Archive as default source' }))
    await vi.waitFor(async () => {
      const [put] = requests('/api/auth/me/preferences').at(-1) ?? []
      expect(await (put as Request).clone().json()).toMatchObject({ cover_source: 'coverartarchive' })
    })

    // Best matches for every album: not on Deezer this time (and from now on).
    fireEvent.click(screen.getByRole('button', { name: 'Apply best matches' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Deezer' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply to 2' }))
    await vi.waitFor(() => expect(requests('/api/libraries/1/artwork/albums/best')).toHaveLength(1))
    const [started] = requests('/api/libraries/1/artwork/albums/best')[0]
    expect(await (started as Request).clone().json()).toEqual({
      show: 'needs',
      low_px: 600,
      sources: ['itunes', 'tidal', 'coverartarchive'],
      item_keys: null,
    })
    await vi.waitFor(async () => {
      const [put] = requests('/api/auth/me/preferences').at(-1) ?? []
      expect(await (put as Request).clone().json()).toMatchObject({
        cover_source: 'coverartarchive',
        best_cover_sources: ['itunes', 'tidal', 'coverartarchive'],
      })
    })
  })

  it('offers only the sources that are set up', async () => {
    usable = ['deezer', 'itunes', 'coverartarchive'] // no Tidal, fanart.tv or web search
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumCovers libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await vi.waitFor(() => expect(requests('/api/libraries/1/artwork/albums/sources')).not.toHaveLength(0))
    fireEvent.click(await screen.findByRole('button', { name: /OK Computer OKNOTOK/ }))
    await vi.waitFor(() =>
      expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Deezer', 'iTunes', 'Cover Art Archive', 'Upload']),
    )

    fireEvent.click(screen.getByRole('button', { name: 'Apply best matches' }))
    expect(
      within(screen.getByRole('group', { name: 'Look on' }))
        .getAllByRole('checkbox')
        .map((c) => c.closest('label')!.textContent),
    ).toEqual(['Deezer', 'iTunes', 'Cover Art Archive'])
    fireEvent.click(screen.getByRole('checkbox', { name: 'Deezer' }))
    fireEvent.click(screen.getByRole('button', { name: 'Apply to 2' }))
    await vi.waitFor(() => expect(requests('/api/libraries/1/artwork/albums/best')).toHaveLength(1))
    const [started] = requests('/api/libraries/1/artwork/albums/best')[0]
    expect(await (started as Request).clone().json()).toEqual({
      show: 'needs',
      low_px: 600,
      sources: ['itunes', 'coverartarchive'],
      item_keys: null,
    })
    // Tidal stays chosen for when it's set up.
    await vi.waitFor(async () => {
      const [put] = requests('/api/auth/me/preferences').at(-1) ?? []
      expect(await (put as Request).clone().json()).toMatchObject({ best_cover_sources: ['itunes', 'tidal', 'coverartarchive'] })
    })
  })
})

it('offers paired servers’ covers, and names the server a cover came from', async () => {
  usable = ['deezer', 'itunes', 'coverartarchive', 'servers']
  Object.assign(oknotok, { source: 'friend:3', source_name: 'Away', applied_at: '2026-12-14T12:00:00Z' })
  try {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumCovers libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: /OK Computer OKNOTOK/ }))
    await vi.waitFor(() =>
      expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual([
        'Deezer',
        'iTunes',
        'Cover Art Archive',
        'Paired servers',
        'Upload',
      ]),
    )
    expect(screen.getByText(/\(from Away\)/)).toBeInTheDocument()
  } finally {
    Object.assign(oknotok, { source: null, source_name: undefined, applied_at: null })
  }
})

it('has a tab for each cover plugin that’s on, before web search, by the plugin’s name', async () => {
  usable = ['deezer', 'itunes', 'search']
  plugins = [
    { id: 'example-covers', source: 'plugin:example-covers', name: 'Example Covers', kind: 'picture', pictures: 'cover', attribution: 'Covers from Example', homepage: null },
    { id: 'example-logos', source: 'plugin:example-logos', name: 'Example Logos', kind: 'picture', pictures: 'logo', attribution: 'Logos from Example', homepage: null },
    { id: 'example-bios', source: 'plugin:example-bios', name: 'Example Bios', kind: 'text', pictures: null, attribution: 'Bios from Example', homepage: null },
  ] // prettier-ignore
  Object.assign(oknotok, { source: 'plugin:gone', applied_at: '2026-12-14T12:00:00Z' })
  try {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumCovers libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: /OK Computer OKNOTOK/ }))
    await vi.waitFor(() =>
      expect(screen.getAllByRole('tab').map((t) => t.textContent)).toEqual(['Deezer', 'iTunes', 'Example Covers', 'Web search', 'Upload']),
    )
    // (A plugin removed since: no longer named.)
    expect(screen.getByText(/\(from a plugin\)/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Example Covers' }))
    expect(await screen.findByText('1400×1400')).toBeInTheDocument()
    expect(requests('/api/libraries/1/artwork/albums/201/plugins/example-covers')).toHaveLength(1)
    // It can be the tab albums open on.
    fireEvent.click(screen.getByRole('button', { name: 'Set Example Covers as default source' }))
    await vi.waitFor(() => expect(requests('/api/auth/me/preferences').length).toBeGreaterThan(0))
    const saved = requests('/api/auth/me/preferences').at(-1)![0] as Request
    expect(await saved.clone().json()).toMatchObject({ cover_source: 'deezer', cover_plugin_default: 'plugin:example-covers' })
  } finally {
    Object.assign(oknotok, { source: null, applied_at: null })
  }
})

it('counts covers as low resolution from 600, 1000 or 1500 px, and sorts the newest first', async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <AlbumCovers libraryId={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await screen.findByRole('list', { name: 'Albums' })
  const last = () => new URL((requests('/api/libraries/1/artwork/albums').at(-1)![0] as Request).url).searchParams
  expect([last().get('low_px'), last().get('sort')]).toEqual(['600', 'smallest'])

  fireEvent.click(screen.getByRole('button', { name: '1000 px' }))
  await vi.waitFor(() => expect(last().get('low_px')).toBe('1000'))
  expect(screen.getByText('Low resolution: under 1000 pixels on the shorter side.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: /^Sort/ }))
  fireEvent.click(screen.getByRole('option', { name: 'Added' }))
  await vi.waitFor(() => expect(last().get('sort')).toBe('added'))
  // Kept for the next visit.
  expect([localStorage.getItem('cover-low-px'), localStorage.getItem('cover-sort')]).toEqual(['1000', 'added'])
  // The limit on the account too: paired servers' covers replace the ones under it.
  await vi.waitFor(async () => {
    const [put] = requests('/api/auth/me/preferences').at(-1) ?? []
    expect(await (put as Request).clone().json()).toMatchObject({ cover_low_px: 1000 })
  })
  fireEvent.click(screen.getByRole('button', { name: /^Sort/ }))
  fireEvent.click(screen.getByRole('option', { name: 'Recently changed' }))
  await vi.waitFor(() => expect(last().get('sort')).toBe('changed'))
})
