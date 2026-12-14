import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AlbumFiles } from './MusicFiles'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderWith(ui: ReactNode, responses: Record<string, unknown>) {
  const fetch = vi.fn(async (input: Request) => {
    const key = `${input.method} ${new URL(input.url).pathname}`
    const body = responses[key]
    return new Response(JSON.stringify(body ?? { detail: 'Not found' }), {
      status: body === undefined ? 404 : 200,
      headers: { 'content-type': 'application/json' },
    })
  })
  vi.stubGlobal('fetch', fetch)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
  return fetch
}

const plex = (title: string, track: number) => ({
  title,
  artist: 'Radiohead',
  album: 'OK Computer',
  albumartist: 'Radiohead',
  track,
  disc: 1,
  year: 1997,
  genre: ['Rock'],
})

describe('Music files', () => {
  // The album page's file cards start closed; these tests are about what's inside them.
  beforeEach(() => {
    for (const card of ['album-tags', 'album-artwork', 'album-tag-history']) localStorage.setItem(`card-open:${card}`, '1')
  })
  afterEach(() => localStorage.clear())

  it("shows an album's file tags, with differences from Plex highlighted", async () => {
    renderWith(<AlbumFiles libraryId={1} albumKey={200} />, {
      'GET /api/libraries/1/files/albums/200': {
        scanned: true,
        tracks: [
          {
            item_key: 300,
            disc: 1,
            number: 2,
            plex: plex('Paranoid Android', 2),
            file: 'Radiohead/OK Computer/02.flac',
            format: 'flac',
            duration_ms: 383_000,
            has_cover: true,
            tags: {
              title: 'Paranoid Android',
              artist: 'Radiohead',
              album: 'OK Computer',
              albumartist: 'Radiohead',
              track: 2,
              date: '1997',
              genre: ['Rock'],
            },
            error: null,
            differences: [],
          },
          {
            item_key: 301,
            disc: 1,
            number: 6,
            plex: plex('Karma Police', 6),
            file: 'Radiohead/OK Computer/06.flac',
            format: 'flac',
            duration_ms: 261_000,
            has_cover: false,
            tags: {
              title: 'Karma Police (Live)',
              artist: 'Radiohead',
              album: 'OK Computer',
              albumartist: 'Radiohead',
              track: 6,
              date: '1997',
              genre: ['Rock'],
            },
            error: null,
            differences: ['title'],
          },
          {
            item_key: 303,
            disc: 1,
            number: 11,
            plex: plex('Lucky', 11),
            file: null,
            format: null,
            duration_ms: null,
            has_cover: false,
            tags: {},
            error: null,
            differences: [],
          },
        ],
      },
    })
    expect(await screen.findByText('1 of 3 tracks are different from the library')).toBeInTheDocument()
    const different = screen.getByLabelText('Karma Police (Live) (library: Karma Police)')
    expect(different).toBeInTheDocument()
    const rows = within(screen.getByRole('table')).getAllByRole('row')
    expect(rows[3].textContent).toContain('no file found')
  })

  it('starts closed, saying whether the files differ, and opens on a click (remembered)', async () => {
    localStorage.clear()
    const album = {
      'GET /api/libraries/1/files/albums/200': {
        scanned: true,
        tracks: [
          {
            item_key: 301,
            disc: 1,
            number: 6,
            plex: plex('Karma Police', 6),
            file: 'Radiohead/OK Computer/06.flac',
            format: 'flac',
            duration_ms: 261_000,
            has_cover: false,
            tags: { title: 'Karma Police (Live)' },
            error: null,
            differences: ['title'],
          },
        ],
      },
    }
    renderWith(<AlbumFiles libraryId={1} albumKey={200} />, album)
    const toggle = await screen.findByRole('button', { name: 'Tags in the files' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByText('1 of 1 tracks are different from the library')).toHaveClass('text-warn')
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    fireEvent.click(toggle)
    expect(screen.getByRole('table')).toBeInTheDocument()
    expect(localStorage.getItem('card-open:album-tags')).toBe('1')
  })

  it('points to the scan when the folder has never been scanned', async () => {
    renderWith(<AlbumFiles libraryId={1} albumKey={200} />, {
      'GET /api/libraries/1/files/albums/200': { scanned: false, tracks: [] },
    })
    expect(await screen.findByRole('link', { name: 'Settings → Library → Folders' })).toHaveAttribute(
      'href',
      '/settings/common/library/folders',
    )
  })
})
