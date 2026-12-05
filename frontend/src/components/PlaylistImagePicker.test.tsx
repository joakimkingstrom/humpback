import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { PlaylistArt } from '../api/playlistArt'
import { PlaylistImagePicker } from './PlaylistImagePicker'

const style = {
  background: 'gradient',
  pattern: 'stripes',
  colors: ['#f2ad45', '#d95926', '#3a1c4a'],
  font: 'Anton',
  text_color: '#ffffff',
  text_size: 'normal',
  text_case: 'upper',
  position: 'bottomleft',
  shadow: true,
  panel: false,
  tag: '',
}
const fetchMock = vi.fn()
let changes: PlaylistArt[] = []

beforeEach(() => {
  changes = []
  fetchMock.mockImplementation(async (input: Request) => {
    const url = new URL(input.url)
    const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
    if (url.pathname === '/api/servers/1/playlist-art/presets')
      return json([
        { id: 1, name: 'Amber night', style, is_default: true, for_gigs: false },
        { id: 2, name: 'Artist photo', style: { ...style, background: 'artist' }, is_default: false, for_gigs: true },
      ])
    if (url.pathname === '/api/servers/1/playlist-art/artist-photos')
      return json([{ url: 'https://assets.fanart.tv/fanart/music/a.jpg', thumb: '/api/servers/1/playlist-art/artist-photo?url=a' }])
    if (url.pathname === '/api/servers/1/playlist-art/preview') {
      const body = await input.clone().json()
      const long = body.title.length > 40
      return json({
        image: 'data:image/jpeg;base64,AAAA',
        fits: !long,
        shown: long ? 'A VERY LONG…' : body.title,
        rows: 1,
        font_px: 200,
        photos: 1,
      })
    }
    return json([])
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  fetchMock.mockReset()
})

function Picker({ title, artistKey = 100 }: { title: string; artistKey?: number | null }) {
  const [art, setArt] = useState<PlaylistArt>({ kind: 'preset', gigs: false, seed: 0, name_on_upload: true })
  return (
    <PlaylistImagePicker
      serverId={1}
      title={title}
      art={art}
      artistKey={artistKey}
      onChange={(next) => {
        changes.push(next)
        setArt(next)
      }}
    />
  )
}

function renderPicker(title: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Picker title={title} />
    </QueryClientProvider>,
  )
}

it('starts on the default preset, and offers its colours and another take', async () => {
  renderPicker('Rock')
  expect(await screen.findByRole('button', { name: 'Amber night' })).toHaveAttribute('aria-pressed', 'true')
  expect(await screen.findByText('One row, letters 200 px tall of 1000', {}, { timeout: 2000 })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: /^Colour 1:/ }))
  fireEvent.change(screen.getByRole('textbox', { name: 'Hex' }), { target: { value: '#000000' } })
  fireEvent.keyDown(screen.getByRole('textbox', { name: 'Hex' }), { key: 'Enter' })
  expect(changes.at(-1)?.colors?.[0]).toBe('#000000')
  fireEvent.click(screen.getByRole('button', { name: 'the preset’s' }))
  expect(changes.at(-1)?.colors).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '↻ New background' }))
  expect(changes.at(-1)?.seed).toBe(1)
})

it('chooses an artist photo, or a random one', async () => {
  renderPicker('Radiohead pre-gig playlist')
  fireEvent.click(await screen.findByRole('button', { name: 'Artist photo' }))
  const group = within(await screen.findByRole('group', { name: 'Photo' }))
  expect(group.getByRole('button', { name: 'Random' })).toHaveAttribute('aria-pressed', 'true')
  fireEvent.click(group.getByRole('button', { name: 'Photo 1' }))
  expect(changes.at(-1)).toMatchObject({ preset_id: 2, photo: 'https://assets.fanart.tv/fanart/music/a.jpg' })
})

it('warns when the name is too long to read', async () => {
  renderPicker('A very long name that will never fit on one image at all')
  expect(await screen.findByText(/too long to read on the image.*“A VERY LONG…”/, {}, { timeout: 2000 })).toBeInTheDocument()
})

it('finds photos on Unsplash, credits them, and tells Unsplash which is chosen', async () => {
  fetchMock.mockImplementation(async (input: Request) => {
    const url = new URL(input.url)
    const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
    if (url.pathname === '/api/servers/1/playlist-art/presets')
      return json([{ id: 1, name: 'Amber night', style, is_default: true, for_gigs: false }])
    if (url.pathname === '/api/servers/1/playlist-art/unsplash')
      return json({
        configured: true,
        pages: 1,
        results: [
          {
            id: 'abc',
            thumb: 'https://images.unsplash.com/photo-1?w=400',
            url: 'https://images.unsplash.com/photo-1?w=1080',
            description: 'a night road',
            photographer: 'A Photographer',
            photographer_url: 'https://unsplash.com/@someone?utm_source=plekstender',
            page_url: 'https://unsplash.com/photos/abc?utm_source=plekstender',
            download_location: 'https://api.unsplash.com/photos/abc/download',
          },
        ],
      })
    if (url.pathname === '/api/servers/1/playlist-art/unsplash/chosen') return new Response(null, { status: 204 })
    if (url.pathname === '/api/servers/1/playlist-art/preview')
      return json({ image: 'data:image/jpeg;base64,AAAA', fits: true, shown: 'NIGHT', rows: 1, font_px: 200, photos: 0 })
    return json([])
  })
  renderPicker('Night')
  fireEvent.click(await screen.findByRole('button', { name: 'Unsplash' }))
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search Unsplash' }), { target: { value: 'night road' } })
  fireEvent.click(await screen.findByRole('button', { name: 'a night road' }, { timeout: 2000 }))
  expect(changes.at(-1)).toMatchObject({ kind: 'photo', unsplash: { id: 'abc', photographer: 'A Photographer' } })
  await vi.waitFor(() => expect(calls('/api/servers/1/playlist-art/unsplash/chosen')).toHaveLength(1))
  expect(await screen.findByText((_, el) => el?.textContent === 'Photo by A Photographer on Unsplash')).toBeInTheDocument()
})

const calls = (path: string) =>
  fetchMock.mock.calls.map(([r]) => r as Request).filter((r) => new URL(r.url).pathname === path && r.method === 'POST')
