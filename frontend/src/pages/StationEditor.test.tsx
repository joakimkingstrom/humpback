import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { StationEditorPage } from './StationEditor'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const style = (colors: string[]) => ({
  background: 'gradient',
  pattern: 'stripes',
  colors,
  font: 'Anton',
  text_color: '#ffffff',
  text_size: 'normal',
  text_case: 'upper',
  position: 'bottomleft',
  shadow: true,
  panel: false,
  tag: '',
})
const station = {
  id: 4,
  name: 'Late night',
  picture: 7,
  picture_preset: null,
  picture_colours: null,
  source: { kind: 'library' },
  dj: 'bridge',
  left_out: [],
  dials: { energy: 0, popularity: 0, crowd: 0, rating: 0, heavy: 0 },
  rules: { queue: 'shown', skip: true, back: true },
  ready_made: null,
}
let put: Record<string, unknown>[]
let drawn: { style: { colors: string[] } }[]

beforeEach(() => {
  put = []
  drawn = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/libraries')
        return json([
          {
            id: 1,
            machine_identifier: 'x',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
            last_connected_at: null,
          },
        ])
      if (url.pathname === '/api/libraries/1/sync') return json({ active: null, last: { status: 'succeeded' }, counts: {} })
      if (url.pathname === '/api/libraries/1/radio/stations') return json([station])
      if (url.pathname === '/api/libraries/1/sonic')
        return json({ available: true, dials: [], own_dials: [{ slug: 'sunny', low: 'Gloomy', high: 'Sunny' }] })
      if (url.pathname === '/api/libraries/1/sonic/instruments')
        return json([
          { name: 'Hammond organ', tracks: 321 },
          { name: 'Talking', tracks: 12 },
        ])
      if (url.pathname === '/api/libraries/1/radio/stations/4' && input.method === 'PUT') {
        const body = await input.json()
        put.push(body)
        return json({ ...station, ...body })
      }
      if (url.pathname === '/api/libraries/1/playlist-art/presets')
        return json([
          { id: 1, name: 'Sunset', is_default: true, style: style(['#f2ad45', '#d95926', '#3a1c4a']) },
          { id: 2, name: 'Night', is_default: false, style: style(['#112233', '#445566', '#778899']) },
        ])
      if (url.pathname === '/api/libraries/1/playlist-art/preview') {
        drawn.push(await input.json())
        return json({ image: 'data:image/png;base64,AA==' })
      }
      if (url.pathname === '/api/libraries/1/playlists/folders')
        return json([
          { id: 1, name: 'Music' },
          { id: 2, name: 'Christmas' },
        ])
      if (url.pathname === '/api/libraries/1/library/albums') return json({ items: [], total: 0, offset: 0, limit: 60, types: {} })
      if (url.pathname === '/api/libraries/1/library/tags' && url.searchParams.get('kind') === 'style')
        return json([{ id: 31, kind: 'style', name: 'Christmas', count: 12 }])
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={['/play/radios/4']}>
        <Routes>
          <Route path="/play/radios/:id" element={<StationEditorPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}
async function recolour(which: number, value: string) {
  fireEvent.click(await screen.findByRole('button', { name: new RegExp(`^Picture colour ${which}`) }))
  // (One of the picker’s swatches.)
  fireEvent.click(within(screen.getByRole('dialog', { name: `Picture colour ${which}` })).getByRole('button', { name: value }))
}

it('gives the picture colours of its own (its look’s, changed), drawn and kept', async () => {
  show()
  await recolour(2, '#30a46c')
  // (The previews are drawn in them.)
  await waitFor(() => expect(drawn.some((d) => d.style.colors.join() === '#f2ad45,#30a46c,#3a1c4a')).toBe(true))
  expect(screen.getByRole('button', { name: 'Style’s own colours' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(put[0]?.picture_colours).toEqual(['#f2ad45', '#30a46c', '#3a1c4a']))
})

it('goes back to a look’s own colours when another look is picked', async () => {
  show()
  await recolour(1, '#3e63dd')
  fireEvent.click(screen.getByRole('radio', { name: 'Night' }))
  expect(screen.queryByRole('button', { name: 'Style’s own colours' })).toBeNull()
  // (The colour itself, no code shown: the button’s name says it.)
  expect(screen.getByRole('button', { name: 'Picture colour 1: #112233' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(put[0]).toMatchObject({ picture_preset: 2, picture_colours: null }))
})

it('leaves out what you pick from the search (Safari too: the field keeps its focus)', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Styles' }))
  const field = screen.getByRole('searchbox', { name: 'Add styles…' })
  fireEvent.focus(field)
  fireEvent.change(field, { target: { value: 'christ' } })
  const option = await screen.findByRole('option', { name: 'Christmas' })
  // Pressing on it doesn’t take the focus from the field (Safari would leave it on nothing,
  // closing the list before the click).
  expect(fireEvent.mouseDown(option)).toBe(false)
  fireEvent.click(option)
  expect(await screen.findByRole('button', { name: 'Stop leaving out Christmas' })).toBeTruthy()
  expect(screen.queryByRole('option', { name: 'Christmas' })).toBeNull()
})

it('leaves out a music folder, picked from the library’s', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Folders' }))
  fireEvent.click(await screen.findByRole('button', { name: /^Leave out a folder/ }))
  fireEvent.click(await screen.findByRole('option', { name: 'Christmas' }))
  expect(await screen.findByRole('button', { name: 'Stop leaving out Christmas' })).toBeTruthy()
  // (Only Music is left: leaving that out too would leave nothing.)
  expect(screen.queryByRole('button', { name: /^Leave out a folder/ })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(put[0]?.left_out).toEqual([{ kind: 'folder', key: 2, name: 'Christmas' }]))
})

it('makes it an instrument radio: the instrument, and how much of it', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: /^Instrument/ }))
  fireEvent.click(await screen.findByRole('option', { name: 'Hammond organ (321)' }))
  expect(screen.getByText('Only tracks with Hammond organ (some or more)')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'A fair bit' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(put[0]?.instrument).toEqual({ name: 'Hammond organ', much: 2 }))
})

it('leaves out tracks something is heard in, from how much of the track up', async () => {
  show()
  const add = async () => {
    fireEvent.click(await screen.findByRole('button', { name: /^Leave out tracks with/ }))
    fireEvent.click(await screen.findByRole('option', { name: 'Talking' }))
  }
  await add()
  expect(screen.getByText('Leaves out tracks with Talking')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Stop leaving out tracks with Talking' }))
  expect(screen.queryByText('Leaves out tracks with Talking')).toBeNull()
  await add()
  fireEvent.click(screen.getByRole('button', { name: 'All through' }))
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(put[0]?.without).toEqual([{ name: 'Talking', much: 4 }]))
})

it('turns the server’s own dials too, and keeps only those that are turned', async () => {
  show()
  const dial = await screen.findByRole('slider', { name: 'Gloomy to sunny' })
  fireEvent.change(dial, { target: { value: '2' } })
  expect(dial.getAttribute('aria-valuetext')).toBe('Very sunny')
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(put[0]?.own_dials).toEqual({ sunny: 2 }))
})

it('saves no dial of the server’s own that’s back in the middle', async () => {
  show()
  const dial = await screen.findByRole('slider', { name: 'Gloomy to sunny' })
  fireEvent.change(dial, { target: { value: '-1' } })
  fireEvent.change(dial, { target: { value: '0' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(put[0]?.own_dials).toEqual({}))
})
