import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ArtistPage } from './LibraryPage'

const album = (key: number, title: string) => ({
  item_key: key,
  title,
  year: 1997,
  thumb: `/library/metadata/${key}/thumb/1`,
  user_rating: null,
  plays: 0,
  popularity: null,
  release_type: 'Album',
  artist_item_key: 100,
  artist_title: 'Radiohead',
})

// Portishead's top song is a cover (SecondHandSongs).
const gloryBox = {
  item_key: 304,
  title: 'Glory Box',
  original_title: null,
  artist_parts: [], // (as the server sends it, for the artist's own tracks)
  disc: 1,
  number: 11,
  duration_ms: 300_000,
  popularity: 800,
  user_rating: null,
  plays: 3,
  album_item_key: 202,
  album_title: 'Dummy',
  album_thumb: null,
  listens: 0,
  seen_live: 0,
  lyrics: null,
  cover_of: {
    artist: 'Isaac Hayes',
    title: "Ike's Rap II",
    url: 'https://secondhandsongs.com/performance/20',
    cover_url: 'https://secondhandsongs.com/performance/2',
    source: 'secondhandsongs',
    artist_item_key: 150,
    original_item_key: 1500,
    original_album_item_key: 1501,
    original_versions: 1,
  },
}

// Radiohead's covers, and their songs covered by others.
const radioheadCovers = {
  covers: [
    {
      item_key: 303,
      title: 'Lucky',
      album_item_key: 201,
      album_title: 'OKNOTOK',
      year: 2017,
      cover_of: {
        artist: null,
        title: 'Lucky Day',
        url: null,
        cover_url: 'https://musicbrainz.org/recording/3',
        source: 'musicbrainz',
        artist_item_key: null,
        original_item_key: null,
        original_album_item_key: null,
        original_versions: 0,
      },
    },
  ],
  covered: [
    {
      item_key: 304,
      title: 'Glory Box',
      artist: 'Portishead',
      artist_item_key: 99,
      album_item_key: 202,
      album_title: 'Dummy',
      year: 1994,
      original_title: 'Karma Police',
      original_item_key: 301,
      original_album_item_key: 200,
      original_versions: 2,
      cover_url: 'https://secondhandsongs.com/performance/4',
      source: 'secondhandsongs',
    },
  ],
}

// Various Artists': the songs on compilations, each credited to its own artist.
const variousCovers = {
  covers: [
    {
      item_key: 410,
      title: 'Hurt',
      artist: 'Johnny Cash',
      artist_item_key: 160,
      album_item_key: 400,
      album_title: 'Trip-Hop Classics',
      year: 2005,
      cover_of: {
        artist: 'Nine Inch Nails',
        title: 'Hurt',
        url: null,
        cover_url: null,
        source: 'secondhandsongs',
        artist_item_key: null,
        original_item_key: null,
        original_album_item_key: null,
        original_versions: 0,
      },
    },
  ],
  covered: [],
}

const artist = (key: number, title: string) => ({
  item_key: key,
  title,
  thumb: null,
  popularity: null,
  user_rating: null,
  plays: 5,
  album_count: 2,
  summary: null,
  art: null,
  country: { 99: 'GB', 101: 'IS' }[key] ?? null,
  years_active:
    key === 99
      ? {
          periods: [
            { start: 1991, end: 1999 },
            { start: 2005, end: null },
          ],
          source: 'Wikipedia',
          url: null,
        }
      : null,
  years_looking: false,
  tags: [],
  similar: key === 99 || key === 101 ? [{ name: 'Massive Attack', item_key: null }] : [],
  albums: [album(200, 'OK Computer'), album(201, 'Kid A')],
  top_tracks: key === 99 ? [gloryBox] : [],
  your_listens: { listens: 0, first_at: null, last_at: null, years: [], songs: [], artist_keys: [], album_key: null },
})

let chose: unknown[] = []
let original: number | null = null
let owner = false
let guest = false // (featured on tracks by others)
let picture: string | null = null

beforeEach(() => {
  chose = []
  original = null
  owner = false
  guest = false
  picture = null
  localStorage.removeItem('artist-cover-size')
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
      const m = url.pathname.match(/^\/api\/libraries\/1\/library\/artists\/(\d+)$/)
      const n = url.pathname.match(/^\/api\/libraries\/1\/library\/artists\/(\d+)\/neighbours$/)
      if (n) {
        const order = [99, 100, 101]
        const i = order.indexOf(Number(n[1]))
        const at = (k: number | undefined) =>
          k ? { item_key: k, title: { 99: 'Portishead', 100: 'Radiohead', 101: 'Sigur Rós' }[k]! } : null
        return json({ previous: at(order[i - 1]), next: at(order[i + 1]) })
      }
      if (url.pathname === '/api/libraries/1/library/artists/100/covers') return json(radioheadCovers)
      if (url.pathname === '/api/libraries/1/library/artists/104/covers') return json(variousCovers)
      if (/^\/api\/libraries\/1\/library\/artists\/(99|101|104)\/appears-on$/.test(url.pathname)) return json({ albums: [] })
      if (url.pathname === '/api/libraries/1/library/artists/100/appears-on')
        return json({
          albums: [
            {
              item_key: 400,
              title: 'Trip-Hop Classics',
              year: 2005,
              thumb: null,
              popularity: null,
              critic_rating: null,
              track_count: 12,
              user_rating: null,
              plays: 0,
              release_type: 'Compilation',
              video: null,
              lyrics: null,
              artist_item_key: 104,
              artist_title: 'Various Artists',
              songs: [
                { item_key: 4001, title: 'Lucky' },
                { item_key: 4005, title: 'Airbag' },
                { item_key: 4009, title: 'Creep' },
                { item_key: 4010, title: 'A Guest Spot', guest: true },
              ],
            },
          ],
          // (Eleven, and ten show at first.)
          featured: Array.from({ length: guest ? 11 : 0 }, (_, i) => ({
            ...gloryBox,
            item_key: 5000 + i,
            title: `Guest spot ${i + 1}`,
            original_title: 'Portishead feat. Radiohead',
            artist_parts: [
              { text: 'Portishead', item_key: 99 },
              { text: ' feat. ', item_key: null },
              { text: 'Radiohead', item_key: 100 },
            ],
          })),
        })
      if (url.pathname.startsWith('/api/libraries/1/library/tracks/303/original')) {
        if ((input as Request).method === 'PUT') {
          const body = await (input as Request).clone().json()
          chose.push(body)
          original = body.item_key
        }
        return json({
          title: 'Lucky Day',
          can_choose: true,
          songs: [
            {
              item_key: 3200,
              title: 'Lucky Day',
              artist: 'The Unknowns',
              artist_item_key: 120,
              album_item_key: 220,
              album_title: 'Early',
              album_thumb: null,
              year: 1970,
              original: original === 3200,
            },
          ],
        })
      }
      if (url.pathname === '/api/libraries/1/library/tracks/301/versions')
        return json({ title: 'Karma Police', artist: 'Radiohead', versions: [] })
      if (m)
        return json({
          ...artist(Number(m[1]), { 99: 'Portishead', 100: 'Radiohead', 101: 'Sigur Rós' }[Number(m[1])] ?? '?'),
          thumb: picture,
        })
      if (url.pathname === '/api/libraries/1/artwork/artists/100')
        return json({
          item_key: 100,
          title: 'Radiohead',
          thumb: picture,
          status: 'none',
          source: null,
          applied_at: null,
          has_mbid: true,
          folder: null,
          folder_saved_at: null,
          folder_error: null,
          folder_queued: false,
          added_at: null,
        })
      if (url.pathname === '/api/libraries/1/artwork/artists/100/candidates') return json({ candidates: [], note: null })
      // (The owner's: no artist.nfo.)
      if (url.pathname === '/api/libraries/1/files/artists/100/nfo') return json(null)
      if (url.pathname.endsWith('/members')) return json({ status: 'none', members: [] })
      if (url.pathname === '/api/libraries')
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
      if (url.pathname === '/api/libraries/1/sync')
        return json({
          active: null,
          last: null,
          last_sync_at: null,
          counts: { artists: 3, albums: 2, tracks: 4, rated_tracks: 0, plays: 0 },
        })
      return json([], 200)
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** The page's <main>: `width` wide in the middle of a `window`-wide window. */
function layout(window_: number, width: number) {
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: window_ })
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    const left = this.tagName === 'MAIN' ? (window_ - width) / 2 : 0
    const w = this.tagName === 'MAIN' ? width : 0
    return { left, right: left + w, width: w, top: 0, bottom: 0, height: 0, x: left, y: 0, toJSON: () => ({}) }
  })
}

function renderArtist(key = 100) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/library/artists/${key}`]}>
        <main>
          <Routes>
            <Route path="/library/artists/:key" element={<ArtistPage />} />
          </Routes>
        </main>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Artist page', () => {
  it('shows just the album under a track of their own', async () => {
    renderArtist(99)
    expect((await screen.findByText('Dummy')).textContent).toBe('Dummy')
  })

  it('shows the albums small, medium or large, and remembers it', async () => {
    renderArtist()
    const cover = async () => (await screen.findByRole('link', { name: /OK Computer/ })).querySelector('img')!.getAttribute('src')
    expect(await cover()).toContain('size=256')
    fireEvent.click(screen.getByRole('button', { name: 'L' }))
    expect(await cover()).toContain('size=512')
    expect(localStorage.getItem('artist-cover-size')).toBe('large')
  })

  it('shows the releases as a grid or a crate (no Stage here)', async () => {
    // A Stage chosen here before falls back to the grid.
    localStorage.setItem('artist-albums-view', 'stage')
    renderArtist()
    await screen.findByRole('link', { name: /OK Computer/ })
    const views = screen.getByRole('group', { name: 'Show the albums as' })
    expect(
      within(views)
        .getAllByRole('button')
        .map((b) => b.getAttribute('aria-label')),
    ).toEqual(['Grid', 'Crate'])
    expect(within(views).getByRole('button', { name: 'Grid' })).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(within(views).getByRole('button', { name: 'Crate' }))
    expect(await screen.findByRole('region', { name: 'Albums, as a crate of records' })).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Cover size' })).toBeNull()
    // The artist's own page: no artist under each album; no widening (that's the Stage's).
    expect(screen.getByRole('link', { name: 'OK Computer' })).toHaveAttribute('href', '/library/albums/200')
    expect(screen.queryByRole('link', { name: 'Radiohead' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Wider/ })).toBeNull()
    expect(localStorage.getItem('artist-albums-view')).toBe('crate')
    localStorage.clear()
  })

  it('lists the albums by others they appear on, with their tracks there', async () => {
    renderArtist()
    const card = (await screen.findByRole('heading', { name: 'Appears on' })).closest('section')!
    expect(within(card).getByRole('link', { name: /Trip-Hop Classics/ })).toHaveAttribute('href', '/library/albums/400')
    expect(within(card).getByRole('link', { name: 'Various Artists' })).toHaveAttribute('href', '/library/artists/104')
    expect(within(card).getByText('Lucky, Airbag, and Creep')).toBeInTheDocument()
  })

  it('lists the tracks by others they are featured on, each artist a link', async () => {
    guest = true
    renderArtist()
    const card = (await screen.findByRole('heading', { name: 'Featured on' })).closest('section')!
    expect(within(card).getAllByRole('listitem')).toHaveLength(10)
    const first = within(card).getByRole('button', { name: 'Guest spot 1' }).closest('li')!
    expect(first).toHaveTextContent('Portishead feat. Radiohead · Dummy')
    expect(within(first).getByRole('link', { name: 'Portishead' })).toHaveAttribute('href', '/library/artists/99')
    expect(within(first).getByRole('link', { name: 'Radiohead' })).toHaveAttribute('href', '/library/artists/100')
    fireEvent.click(within(card).getByRole('button', { name: 'Show all 11' }))
    expect(within(card).getAllByRole('listitem')).toHaveLength(11)
    // Appears on keeps to the tracks of their own.
    const appears = screen.getByRole('heading', { name: 'Appears on' }).closest('section')!
    expect(within(appears).queryByText(/A Guest Spot/)).toBeNull()
  })

  it('says whose track a cover is, artist first, linking to them in the library', async () => {
    renderArtist(99)
    const artistLink = await screen.findByRole('link', { name: 'Isaac Hayes' })
    expect(artistLink).toHaveAttribute('href', '/library/artists/150')
    expect(artistLink.parentElement).toHaveTextContent("Cover of Isaac Hayes · Ike's Rap II")
    // One release of the original: its album.
    expect(screen.getByRole('link', { name: "Ike's Rap II" })).toHaveAttribute('href', '/library/albums/1501')
    // The cover itself on SecondHandSongs, as an icon.
    expect(screen.getByRole('link', { name: 'This cover on SecondHandSongs' })).toHaveAttribute(
      'href',
      'https://secondhandsongs.com/performance/2',
    )
  })

  it('lists the artist’s covers, and their tracks covered by others', async () => {
    renderArtist(100)
    const theirs = await screen.findByRole('list', { name: 'Their covers' })
    expect(theirs).toHaveTextContent('Lucky · 2017')
    expect(theirs).toHaveTextContent('Cover of Lucky Day') // MusicBrainz's: no original artist
    const covered = screen.getByRole('list', { name: 'Covered by others' })
    expect(covered).toHaveTextContent('Portishead · Glory Box · 1994')
    expect(covered).toHaveTextContent('Their version: Karma Police')
    expect(screen.getByRole('link', { name: 'Portishead' })).toHaveAttribute('href', '/library/artists/99')
    // Two releases of their version: every version, in the dialog.
    fireEvent.click(screen.getByRole('button', { name: 'Karma Police' }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })

  it('says who a compilation’s cover is by (artist, then track), as the covers card of Various Artists', async () => {
    renderArtist(104)
    const covers = await screen.findByRole('list', { name: 'Covers' })
    expect(covers).toHaveTextContent('Johnny Cash · Hurt · 2005')
    expect(within(covers).getByRole('link', { name: 'Johnny Cash' })).toHaveAttribute('href', '/library/artists/160')
    expect(covers).toHaveTextContent('Cover of Nine Inch Nails · Hurt')
  })

  it('lists the tracks a cover with no original artist may be of, to choose the original', async () => {
    renderArtist(100)
    const theirs = await screen.findByRole('list', { name: 'Their covers' })
    // No original artist (as MusicBrainz's covers): the title opens the library's songs of it.
    fireEvent.click(within(theirs).getByRole('button', { name: 'Lucky Day' }))
    const songs = await screen.findByRole('list', { name: 'Tracks with this title' })
    expect(songs).toHaveTextContent('The Unknowns · Lucky Day')
    fireEvent.click(within(songs).getByRole('button', { name: 'This is the original' }))
    await vi.waitFor(() => expect(chose).toEqual([{ item_key: 3200, cover: true }]))
    expect(await within(songs).findByText('The original')).toBeInTheDocument()
  })

  it('explains similar artists, wherever the artist is from', async () => {
    renderArtist(99) // Portishead, from Britain
    fireEvent.click(await screen.findByRole('button', { name: 'About similar artists' }))
    expect(screen.getByRole('note')).toHaveTextContent(/less reliable for lesser-known artists.*rather than what they sound like/)
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('note')).toBeNull()
  })

  it('shows the years they’ve been active beside the flag', async () => {
    renderArtist(99) // Portishead: 1991–99, and again from 2005
    const flag = await screen.findByRole('img', { name: 'From United Kingdom' })
    expect(flag.closest('span.flex')).toHaveTextContent('1991–99, 2005–')
  })

  it('steps to the previous and next artist by name', async () => {
    layout(1600, 1152) // 224 px either side
    renderArtist()
    const next = await screen.findByRole('link', { name: 'Next artist: Sigur Rós' })
    // In the margin, outside the content (which starts at 224 px).
    expect(next.style.right).toBe('168px')
    expect(screen.getByRole('link', { name: 'Previous artist: Portishead' }).style.left).toBe('168px')
    expect(screen.getByRole('link', { name: 'Previous artist: Portishead' })).toHaveAttribute('href', '/library/artists/99')
    fireEvent.click(next)
    expect(await screen.findByRole('heading', { name: 'Sigur Rós' })).toBeInTheDocument()
    // The last one: no next.
    expect(await screen.findByRole('link', { name: 'Previous artist: Radiohead' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /^Next artist/ })).not.toBeInTheDocument()
  })

  it('leaves the arrows out when the margins are too narrow for them', async () => {
    layout(1200, 1152) // 24 px either side
    renderArtist()
    expect(await screen.findByRole('heading', { name: 'Radiohead' })).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByRole('link', { name: /artist:/ })).not.toBeInTheDocument()
  })

  it('opens the artist’s picture larger in a card', async () => {
    picture = '/library/metadata/100/thumb/7'
    renderArtist(100)
    fireEvent.click(await screen.findByRole('button', { name: 'Show Radiohead’s picture larger' }))
    const card = screen.getByRole('dialog', { name: 'Radiohead' })
    expect(within(card).getByRole('img', { name: 'Radiohead' })).toHaveAttribute(
      'src',
      '/api/libraries/1/image?path=%2Flibrary%2Fmetadata%2F100%2Fthumb%2F7&size=1000',
    )
    // Not the server's owner: nothing to change.
    expect(within(card).queryByRole('button', { name: 'Find a better picture' })).not.toBeInTheDocument()
  })

  it('lets the server’s owner find a better picture from there, and go back', async () => {
    owner = true
    picture = '/library/metadata/100/thumb/7'
    renderArtist(100)
    fireEvent.click(await screen.findByRole('button', { name: 'Show Radiohead’s picture larger' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Find a better picture' }))
    // The Artist logos page's editor, for this artist: now and new side by side, and the sources.
    expect(await screen.findByText('Choose an image below')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(screen.getByRole('tab', { name: 'fanart.tv' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '← The picture' }))
    expect(await screen.findByRole('button', { name: 'Find a better picture' })).toBeInTheDocument()
  })

  it('with no picture yet: the owner goes straight to finding one; anyone else has nothing to open', async () => {
    renderArtist(100)
    await screen.findByRole('heading', { level: 1, name: 'Radiohead' })
    expect(screen.queryByRole('button', { name: /Radiohead’s picture|picture for Radiohead/ })).not.toBeInTheDocument()
    cleanup()
    owner = true
    renderArtist(100)
    fireEvent.click(await screen.findByRole('button', { name: 'Find a picture for Radiohead' }))
    expect(await screen.findByText('Choose an image below')).toBeInTheDocument()
    // Back: there's no picture to go back to, so the card closes.
    fireEvent.click(screen.getByRole('button', { name: '← The picture' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('in Play: Plex’s picture first in the header, fanart.tv’s only without one', async () => {
    localStorage.setItem('humpback-play-mode', '1')
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (input) => {
      const path = new URL((input as Request).url).pathname
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (path === '/api/libraries/1/library/artists/99')
        return json({ ...artist(99, 'Portishead'), art: '/library/metadata/99/art/1', fanart: { background: true, logo: false } })
      return base(input)
    })
    renderArtist(99)
    await screen.findByText('Portishead', { selector: 'span' })
    expect(screen.getByTestId('hero-picture').querySelector('img')!.getAttribute('src')).toBe(
      '/api/libraries/1/image?path=%2Flibrary%2Fmetadata%2F99%2Fart%2F1&size=1600',
    )
  })

  it('in Play: Various Artists get a header made of their releases’ covers, shuffled on request', async () => {
    localStorage.setItem('humpback-play-mode', '1')
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (input) => {
      const path = new URL((input as Request).url).pathname
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (path === '/api/libraries/1/library/artists/99') {
        const one = artist(99, 'Various Artists')
        const albums = Array.from({ length: 12 }, (_, n) => ({ ...one.albums[0], item_key: 500 + n, thumb: `/own/cover-${n}` }))
        return json({ ...one, albums })
      }
      return base(input)
    })
    renderArtist(99)
    const collage = await screen.findByTestId('hero-collage')
    const order = () => [...collage.querySelectorAll('img')].map((i) => new URL(i.src, 'http://x').searchParams.get('path'))
    const first = order()
    // Far more than a handful: every cover, gone through again until the header is full.
    expect(first.length).toBe(96)
    expect(new Set(first.slice(0, 12)).size).toBe(12)
    fireEvent.click(screen.getByRole('button', { name: 'Shuffle the picture' }))
    expect(order()).not.toEqual(first)
    expect(new Set(order()).size).toBe(12)
    localStorage.removeItem('humpback-play-mode')
  })

  it('in Play: a picture header (decided at once), the name only in it, no …, the flag by the rating', async () => {
    localStorage.setItem('humpback-play-mode', '1')
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (input) => {
      const path = new URL((input as Request).url).pathname
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (path === '/api/libraries/1/library/artists/99')
        return json({ ...artist(99, 'Portishead'), fanart: { background: true, logo: false } })
      if (path === '/api/libraries/1/library/artists/99/sounds-like') return json([{ name: 'Massive Attack', item_key: 140 }])
      return base(input)
    })
    renderArtist(99)
    await screen.findByText('Portishead', { selector: 'span' })
    expect(screen.getByTestId('hero-picture').querySelector('img')!.getAttribute('src')).toBe(
      '/api/libraries/1/library/artists/99/fanart/background',
    )
    expect(screen.getByRole('heading', { level: 1, name: 'Portishead' }).closest('.sr-only')).not.toBeNull()
    expect(screen.queryByRole('button', { name: 'More for Portishead' })).toBeNull()
    expect(screen.getByRole('img', { name: 'From United Kingdom' }).parentElement!.closest('div')!.textContent).toContain('scrobbles')
    // Sounds like (by sound), beside Similar artists (by listeners).
    const sounds = await screen.findByRole('heading', { name: 'Sounds like' })
    expect(
      within(sounds.closest('section') ?? sounds.parentElement!.parentElement!).getByRole('link', { name: 'Massive Attack' }),
    ).toHaveAttribute('href', '/library/artists/140')
    localStorage.removeItem('humpback-play-mode')
  })

  it('the owner’s pencil for the header, in Play and in Explore; a chosen picture comes before the library’s own', async () => {
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (input) => {
      const path = new URL((input as Request).url).pathname
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (path === '/api/libraries/1/library/artists/100')
        return json({
          ...artist(100, 'Portishead'),
          art: '/library/metadata/100/art/1',
          fanart: { background: true, logo: false, background_chosen: true },
        })
      if (path === '/api/libraries/1/library/artists/100/fanart/background/choices')
        return json({ choices: [], chosen: 'upload', note: null })
      return base(input)
    })
    owner = true
    // Explore: by the name.
    renderArtist()
    // (Locked: a picture chosen here, which stays until it's unlocked; the lock in the dialog's header.)
    fireEvent.click(await screen.findByRole('button', { name: 'Choose Portishead’s header' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Header picture' }))
    expect(await screen.findByRole('switch', { name: 'Lock the picture' })).toHaveAttribute('aria-checked', 'true')
    cleanup()
    // Play: in the header, which shows the chosen picture, not the library's.
    localStorage.setItem('humpback-play-mode', '1')
    renderArtist()
    await screen.findByText('Portishead', { selector: 'span' })
    expect(screen.getByTestId('hero-picture').querySelector('img')!.getAttribute('src')).toBe(
      '/api/libraries/1/library/artists/100/fanart/background',
    )
    expect(await screen.findByRole('button', { name: /^Choose Portishead’s header/ })).toBeInTheDocument()
    cleanup()
    // Not the owner: no pencil.
    owner = false
    renderArtist()
    await screen.findByText('Portishead', { selector: 'span' })
    expect(screen.queryByRole('button', { name: /^Choose Portishead’s header/ })).toBeNull()
    localStorage.removeItem('humpback-play-mode')
  })

  it('Play: an artist with no header picture has the owner’s pencil by the name', async () => {
    const base = vi.mocked(fetch).getMockImplementation()!
    vi.mocked(fetch).mockImplementation(async (input) => {
      const path = new URL((input as Request).url).pathname
      if (path === '/api/libraries/1/library/artists/100')
        return new Response(
          JSON.stringify({ ...artist(100, 'Portishead'), art: null, fanart: { background: false, logo: false, background_chosen: false } }),
          { headers: { 'content-type': 'application/json' } },
        )
      return base(input)
    })
    owner = true
    localStorage.setItem('humpback-play-mode', '1')
    renderArtist()
    const name = await screen.findByRole('heading', { level: 1, name: 'Portishead' })
    expect(within(name.parentElement!).getByRole('button', { name: /^Choose Portishead’s header/ })).toBeInTheDocument()
    cleanup()
    // Not the owner: none.
    owner = false
    renderArtist()
    await screen.findByRole('heading', { level: 1, name: 'Portishead' })
    expect(screen.queryByRole('button', { name: /^Choose Portishead’s header/ })).toBeNull()
    localStorage.removeItem('humpback-play-mode')
  })

  it('in Play: no round picture under a header with a picture, when that’s chosen', async () => {
    localStorage.setItem('humpback-play-mode', '1')
    const base = vi.mocked(fetch).getMockImplementation()!
    const serve = (logo: boolean, hide: boolean) =>
      vi.mocked(fetch).mockImplementation(async (input) => {
        const path = new URL((input as Request).url).pathname
        const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
        if (path === '/api/libraries/1/library/artists/99')
          return json({ ...artist(99, 'Portishead'), thumb: '/library/metadata/99/thumb/1', fanart: { background: true, logo } })
        if (path === '/api/auth/me') return json({ id: 1, username: 'me', preferences: { player: { hide_artist_picture: hide } } })
        return base(input)
      })
    const round = () => document.querySelector('img[src*="%2F99%2Fthumb%2F1"]')
    // Chosen, and the header has the logo: only the header.
    serve(true, true)
    renderArtist(99)
    expect(await screen.findByRole('img', { name: 'Portishead' })).toHaveAttribute('src', '/api/libraries/1/library/artists/99/fanart/logo')
    await vi.waitFor(() => expect(round()).toBeNull())
    cleanup()
    // Chosen, and no logo: the header has the name instead, and is still all there is.
    serve(false, true)
    renderArtist(99)
    await screen.findByText('Portishead', { selector: 'span' })
    await vi.waitFor(() => expect(round()).toBeNull())
    cleanup()
    // Not chosen: the picture stays.
    serve(true, false)
    renderArtist(99)
    await screen.findByRole('img', { name: 'Portishead' })
    await vi.waitFor(() => expect(round()).not.toBeNull())
    localStorage.removeItem('humpback-play-mode')
  })
})
