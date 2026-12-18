import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { About } from './AboutLyrics'
import type { QueueItem } from '../api/player'

let dev = false
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
const artist = (key: number, title: string, summary: string) => ({
  item_key: key,
  title,
  country: null,
  summary,
  similar: [],
  tags: [],
  thumb: null,
  art: null,
})
const item = (over: Partial<QueueItem>) =>
  ({
    item_id: 1,
    item_key: 500,
    title: 'Over the Rainbow',
    artist: 'Chet Baker',
    album: 'Jazz After Dinner',
    album_item_key: 300,
    artist_item_key: 100,
    duration_ms: 200_000,
    thumb: null,
    ...over,
  }) as QueueItem

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/dev') return json({ dev })
      if (url.pathname === '/api/libraries/1/library/artists/100') return json(artist(100, 'Various Artists', ''))
      if (url.pathname === '/api/libraries/1/library/artists/200') return json(artist(200, 'Chet Baker', 'An American trumpeter.'))
      if (url.pathname === '/api/libraries/1/library/artists/400')
        return json({
          ...artist(400, 'Portishead', 'A trio from Bristol.'),
          art: '/library/metadata/400/art',
          fanart: { background: true, logo: true, version: 2 },
        })
      if (url.pathname === '/api/libraries/1/library/artists/401')
        return json({
          ...artist(401, 'Russian Circles', 'An instrumental trio from Chicago.'),
          art: '/library/metadata/401/art',
          fanart: { background: true, background_chosen: true, logo: false, version: 3 },
        })
      if (url.pathname === '/api/libraries/1/library/search')
        return json({
          artists:
            url.searchParams.get('q') === 'Chet Baker'
              ? [
                  { item_key: 201, title: 'Chet Baker Quartet', thumb: null, subtitle: null },
                  { item_key: 200, title: 'Chet Baker', thumb: null, subtitle: null },
                ]
              : [],
          albums: [],
          songs: [],
        })
      if (url.pathname.endsWith('/members')) return json({ status: 'none', members: [] })
      if (url.pathname === '/api/libraries/1/library/albums/300')
        return json({
          item_key: 300,
          title: 'Jazz After Dinner',
          year: 2021,
          summary: null,
          tracks: [],
          critic_rating: null,
          user_rating: null,
          plays: 0,
        })
      if (url.pathname === '/api/libraries/1/sonic/tracks/500')
        return json({
          audio_id: 'flac-md5:1',
          measures: { key: 'A', mode: 'minor', key_strength: 0.8, tempo_bpm: 119.6, tempo_strength: 0.4 },
          styles: [
            { style: 'Jazz---Cool Jazz', score: 0.6 },
            { style: 'Rock---Doom Metal', score: 0.01 },
          ],
          heavy: -0.8,
          energy: null,
          curves: {},
          instruments: [{ name: 'Trumpet', share: 0.5, along: '0099' }],
        })
      if (url.pathname.startsWith('/api/libraries/1/sonic/tracks/')) return new Response('{}', { status: 404 })
      return json({})
    }),
  )
})
afterEach(() => {
  dev = false
  cleanup()
  vi.unstubAllGlobals()
})

function show(it: QueueItem) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <About libraryId={1} item={it} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('is about a compilation track’s own artist, not Various Artists', async () => {
  show(item({}))
  expect(await screen.findByText('An American trumpeter.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Chet Baker' })).toBeTruthy()
  expect(screen.queryByText('Various Artists')).toBeNull()
})

it('stays with the album’s artist when the track’s own isn’t in the library', async () => {
  show(item({ artist: 'Somebody Unknown' }))
  expect(await screen.findByRole('button', { name: 'Various Artists' })).toBeTruthy()
})

it('says what the track sounds like, once it has been analysed', async () => {
  show(item({}))
  const sound = await screen.findByRole('region', { name: 'The sound' })
  expect(sound.textContent).toContain('KeyA minor')
  expect(sound.textContent).toContain('Tempo120 BPM')
  expect(sound.textContent).toContain('HeavinessVery soft')
  expect(sound.textContent).not.toContain('Energy')
  expect(sound.textContent).toContain('Sounds likeCool Jazz')
  expect(sound.textContent).not.toContain('Doom Metal')
  expect(screen.getByRole('img', { name: 'Where Trumpet is heard along the track' }).children).toHaveLength(4)
})

it('says nothing of the sound of a track that hasn’t been', async () => {
  show(item({ item_key: 501 }))
  expect(await screen.findByText('An American trumpeter.')).toBeTruthy()
  expect(screen.queryByRole('region', { name: 'The sound' })).toBeNull()
})

it('puts the artist’s logo on their picture, in place of their name under the heading', async () => {
  show(item({ artist: 'Portishead', artist_item_key: 400 }))
  expect(await screen.findByText('A trio from Bristol.')).toBeTruthy()
  const logo = screen.getByRole('button', { name: 'Portishead' })
  const img = logo.querySelector('img')!
  expect(img.getAttribute('src')).toBe('/api/libraries/1/library/artists/400/fanart/logo?v=2')
  expect(logo.dataset.click).toBe('open')
  // (The heading's still there for a screen reader, but not shown.)
  expect(screen.getByRole('heading', { name: 'Portishead' }).className).toContain('sr-only')
  // A logo that won't load: the name's back.
  fireEvent.error(img)
  expect(screen.getByRole('heading', { name: 'Portishead' }).className).not.toContain('sr-only')
  expect(screen.getByRole('button', { name: 'Portishead' }).querySelector('img')).toBeNull()
})

it('shows every number the analysis has, in dev mode, the unsure ones too', async () => {
  dev = true
  show(item({ artist: 'Chet Baker', artist_item_key: 200 }))
  fireEvent.click(await screen.findByRole('button', { name: 'The analysis’s numbers' }))
  const measures = screen.getByLabelText('Measures')
  expect(measures).toHaveTextContent('A minor, strength 0.8 (shown)')
  expect(measures).toHaveTextContent('119.6 BPM, strength 0.4 (shown)')
  const styles = screen.getByRole('list', { name: 'Styles' })
  expect(styles).toHaveTextContent('Jazz · Cool Jazz0.600')
  expect(styles).toHaveTextContent('Rock · Doom Metal0.010') // (too unsure to be shown above)
})

it('keeps the analysis’s numbers to dev mode', async () => {
  show(item({ artist: 'Chet Baker', artist_item_key: 200 }))
  expect(await screen.findByRole('region', { name: 'The sound' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'The analysis’s numbers' })).toBeNull()
})

it('shows the picture the owner chose for the artist’s page, before the library’s own', async () => {
  show(item({ artist: 'Russian Circles', artist_item_key: 401 }))
  expect(await screen.findByText('An instrumental trio from Chicago.')).toBeTruthy()
  const picture = document.querySelector('img')!
  expect(picture.getAttribute('src')).toBe('/api/libraries/1/library/artists/401/fanart/background?v=3')
  // One that won't load: the library's own.
  fireEvent.error(picture)
  expect(document.querySelector('img')!.getAttribute('src')).toContain(encodeURIComponent('/library/metadata/401/art'))
})

it('shows the library’s own picture when the owner chose none', async () => {
  show(item({ artist: 'Portishead', artist_item_key: 400 }))
  expect(await screen.findByText('A trio from Bristol.')).toBeTruthy()
  expect(document.querySelector('img')!.getAttribute('src')).toContain(encodeURIComponent('/library/metadata/400/art'))
})
