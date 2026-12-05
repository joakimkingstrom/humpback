import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { MixTapeMakerPage } from './MixTapeMaker'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
// Twenty-five songs of ten minutes: four a side on a tape (90 minutes), seven on a CD (74).
const songs = Array.from({ length: 25 }, (_, i) => ({
  rating_key: 300 + i,
  title: `Song ${i + 1}`,
  artist: 'Radiohead',
  artist_key: 100,
  album: 'OK Computer',
  thumb: null,
  duration_ms: 600_000,
  rating: null,
}))
let made: Record<string, unknown>[] = []
let kept: Record<string, unknown>[] = []

beforeEach(() => {
  made = []
  kept = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/servers')
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            music_section_keys: ['3'],
          },
        ])
      if (path === '/api/servers/1/sync')
        return json({
          active: null,
          last: null,
          last_sync_at: null,
          counts: { artists: 2, albums: 1, tracks: 4, rated_tracks: 0, plays: 0 },
          incremental_minutes: 30,
          full_days: 7,
        })
      if (path === '/api/servers/1/playlists/12')
        return json({ id: 12, name: 'Drive up the coast', last_built_at: '2026-12-01T00:00:00Z', status: 'ok' })
      if (path === '/api/servers/1/playlists/12/songs') return json({ songs, built: true })
      if (path === '/api/servers/1/playlist-art/presets') return json([])
      if (path === '/api/artwork/fonts')
        return json([
          { name: 'Handwriting', fonts: ['Indie Flower', 'Pacifico'] },
          { name: 'Serif', fonts: ['Lora'] },
        ])
      if (path === '/api/sharing')
        return json({
          enabled: true,
          can_enable: true,
          addresses: [{ url: 'https://music.example.org', source: 'APP_URL', https: true }],
          address: 'https://music.example.org',
          expiry: 'never',
          bandwidth_mb: 2000,
        })
      if (path === '/api/servers/1/mixes/search')
        return json([{ rating_key: 900, title: 'Glory Box', artist: 'Portishead', thumb: null, duration_ms: 300_000 }])
      if (path === '/api/servers/1/mixes' && input.method === 'POST') {
        const body = await input.clone().json()
        kept.push(body)
        return json(
          {
            id: 31,
            kind: body.kind,
            title: body.look.title,
            look: body.look,
            count: body.songs.length,
            playlist_id: body.playlist_id,
            picture: false,
            updated_at: '2026-12-03T00:00:00Z',
            songs: [],
          },
          201,
        )
      }
      if (path === '/api/servers/1/mixes/31')
        return json({
          id: 31,
          kind: 'cd',
          title: 'To William',
          look: {
            title: 'To William',
            note: '',
            message: '',
            hand: 'caveat',
            shell: 'cream',
            disc: 'silver',
            paper: 'cream',
            ink: 'blue',
            sound: 'played',
          },
          count: 1,
          playlist_id: null,
          picture: false,
          updated_at: '2026-12-03T00:00:00Z',
          songs: [{ rating_key: 900, title: 'Glory Box', artist: 'Portishead', thumb: null, duration_ms: 300_000 }],
        })
      if (path === '/api/servers/1/shares') {
        made.push(await input.clone().json())
        return json(
          {
            id: 4,
            token: 'tok',
            kind: 'tape',
            title: 'Drive up the coast',
            subtitle: null,
            created_at: '2026-12-02T00:00:00Z',
            expires_at: null,
            revoked_at: null,
            plays: 0,
            by: 'me',
          },
          201,
        )
      }
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const open = (kind: string, at = `/play/mixtape/12?kind=${kind}`) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="/play/mixtape/:id" element={<MixTapeMakerPage />} />
          <Route path="/play/mixtape/saved/:mix" element={<MixTapeMakerPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )

const onIt = () => screen.getAllByRole('button', { name: /^Take .* off$/ }).length

it('puts on as many as fit, side A first; a CD holds less', async () => {
  open('tape')
  expect(await screen.findByRole('heading', { name: 'Record a mix tape' })).toBeTruthy()
  expect(onIt()).toBe(8)
  expect(screen.getByText('Side A', { selector: 'li' })).toBeTruthy()
  expect(screen.getByText('Side B', { selector: 'li' })).toBeTruthy()
  // A CD: what doesn't fit comes off the end.
  fireEvent.click(screen.getByRole('button', { name: 'A CD' }))
  expect(onIt()).toBe(7)
  expect(screen.getByText('Took 1 off the end to fit 74 minutes')).toBeTruthy()
  // Room for one more only once one's off.
  fireEvent.click(screen.getByRole('button', { name: 'Put it on' }))
  expect(screen.getByText(/That won’t fit/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Take Song 1 off' }))
  fireEvent.click(screen.getByRole('button', { name: 'Put it on' }))
  expect(onIt()).toBe(7)
})

it('puts a track on side B while side A has room, and numbers each side from 1', async () => {
  open('tape')
  expect(await screen.findByRole('heading', { name: 'Record a mix tape' })).toBeTruthy()
  // 8 tracks of 10 minutes: 4 a side. One off side A, then one onto side B (A keeps its room).
  fireEvent.click(screen.getByRole('button', { name: 'Take Song 1 off' }))
  fireEvent.click(screen.getByRole('button', { name: 'Side B' }))
  fireEvent.change(screen.getByLabelText('Find a track to put on'), { target: { value: 'Glory' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Put Glory Box on' }))
  const sideB = screen.getByText('Side B', { selector: 'li' })
  const row = screen.getByRole('button', { name: 'Take Glory Box off' }).closest('li')!
  expect(sideB.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(row.textContent).toMatch(/^5/) // (side B's fifth)
  expect(screen.getByRole('button', { name: 'Take Song 2 off' }).closest('li')!.textContent).toMatch(/^1/) // (side A's first)
  expect(screen.getByText(/15:00 left on side A, 0:00 on side B/)).toBeTruthy()
})

it('makes the link with its songs and its look', async () => {
  open('tape')
  fireEvent.change(await screen.findByLabelText('The note'), { target: { value: 'For the drive. x Sam' } })
  fireEvent.click(screen.getByRole('radio', { name: 'Marker' }))
  fireEvent.click(within(screen.getByRole('radiogroup', { name: 'The cassette’s colour' })).getByRole('radio', { name: 'Red' }))
  fireEvent.click(screen.getAllByRole('button', { name: 'Create link' })[0]) // (beside the preview, and at the foot on narrow windows)
  const dialog = await screen.findByRole('dialog', { name: /Share Drive up the coast/ })
  fireEvent.click(await within(dialog).findByRole('button', { name: 'Make the link' }))
  await screen.findByLabelText('The link')
  expect(made).toHaveLength(1)
  expect(made[0]).toMatchObject({
    kind: 'tape',
    rating_key: 12,
    songs: songs.slice(0, 8).map((s) => s.rating_key),
    look: { title: 'Drive up the coast', message: 'For the drive. x Sam', hand: 'marker', shell: 'red', sound: 'played' },
    picture: null,
  })
})

it('records one from scratch: tracks found anywhere, then kept to come back to', async () => {
  open('tape', '/play/mixtape/new?kind=tape')
  expect(await screen.findByRole('heading', { name: /mix tape/ })).toBeTruthy()
  expect(screen.queryAllByRole('button', { name: /^Take .* off$/ })).toHaveLength(0)
  fireEvent.change(screen.getByRole('searchbox', { name: 'Find a track to put on' }), { target: { value: 'glory' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Put Glory Box on' }))
  expect(screen.getByRole('button', { name: 'Take Glory Box off' })).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'To William' } })
  fireEvent.click(screen.getAllByRole('button', { name: 'Save' })[0])
  expect(await screen.findByText(/^Saved: it’s in Mixes → Share/)).toBeTruthy()
  expect(kept[0]).toMatchObject({ kind: 'tape', songs: [900], playlist_id: null, look: { title: 'To William' } })
})

it('opens a kept one as it was left', async () => {
  open('cd', '/play/mixtape/saved/31')
  expect(await screen.findByRole('button', { name: 'Take Glory Box off' })).toBeTruthy()
  expect(screen.getByLabelText('Title')).toHaveValue('To William')
  expect(screen.getAllByRole('button', { name: 'Save' }).length).toBeGreaterThan(0)
})

it('moves a track, takes a colour of its own, and puts the picture over the whole front', async () => {
  open('cd')
  // Moved down one (the arrow keys on its handle; dragging does the same).
  fireEvent.keyDown(await screen.findByRole('button', { name: 'Move Song 1' }), { key: 'ArrowDown' })
  const order = () => screen.getAllByRole('button', { name: /^Take .* off$/ }).map((b) => b.getAttribute('aria-label'))
  expect(order().slice(0, 2)).toEqual(['Take Song 2 off', 'Take Song 1 off'])
  // A paper of its own (the app's colour picker: a hex field).
  fireEvent.click(screen.getByRole('button', { name: /^Your own paper/ }))
  const hex = within(screen.getByRole('dialog', { name: 'Your own paper' })).getByRole('textbox')
  fireEvent.change(hex, { target: { value: '#e8d5f0' } })
  fireEvent.keyDown(hex, { key: 'Enter' })
  // The placeholders.
  expect(screen.getByLabelText('Title')).toHaveAttribute('placeholder', 'To William')
  expect(screen.getByLabelText('Underneath')).toHaveAttribute(
    'placeholder',
    'Listen to Tommy with a candle burning, and you will see your entire future.',
  )
  fireEvent.click(screen.getAllByRole('button', { name: 'Create link' })[0])
  const dialog = await screen.findByRole('dialog', { name: /Share Drive up the coast/ })
  fireEvent.click(await within(dialog).findByRole('button', { name: 'Make the link' }))
  await screen.findByLabelText('The link')
  expect(made[0]).toMatchObject({ kind: 'cd', songs: [301, 300, 302, 303, 304, 305, 306], look: { paper: '#e8d5f0', cover: 'half' } })
})

it('offers the handwriting fonts added in Settings too', async () => {
  open('tape')
  fireEvent.change(await screen.findByLabelText('The note'), { target: { value: 'x Sam' } })
  const hands = screen.getByRole('radiogroup', { name: 'Its handwriting' })
  // The app's six, then the Handwriting fonts offered (Indie Flower is one of the six already).
  const pacifico = await within(hands).findByRole('radio', { name: 'Pacifico' })
  expect(within(hands).getAllByRole('radio')).toHaveLength(7)
  expect(within(hands).queryByRole('radio', { name: 'Lora' })).toBeNull()
  fireEvent.click(pacifico)
  fireEvent.click(screen.getAllByRole('button', { name: 'Create link' })[0])
  const dialog = await screen.findByRole('dialog', { name: /Share Drive up the coast/ })
  fireEvent.click(await within(dialog).findByRole('button', { name: 'Make the link' }))
  await screen.findByLabelText('The link')
  expect(made[0]).toMatchObject({ look: { hand: 'font:Pacifico' } })
})
