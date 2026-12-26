import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { BetterCopyButton, BetterCopyDialog } from './BetterCopy'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const copy = {
  state: 'found',
  album_id: 7,
  qualities: ['MP3-320'],
  profile: 'Lossy',
  aim: 'High Quality Lossy',
  wanted: false,
  downloading: [],
  upgrades: [] as unknown[],
}

const flac = {
  guid: 'flac',
  indexer_id: 3,
  indexer: 'Indexer',
  title: 'CHVRCHES - The Bones of What You Believe (FLAC)',
  size: 400_000_000,
  quality: 'FLAC',
  protocol: 'usenet',
  seeders: null,
  leechers: null,
  age_days: 4843,
  approved: false,
  rejections: ['FLAC is not wanted in profile'],
  profile_takes: false,
}

function serve() {
  const grabbed: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname.endsWith('/better-copy/releases')) return json([flac])
      if (url.pathname.endsWith('/better-copy/grab')) {
        grabbed.push(await input.json())
        copy.upgrades = [{ title: flac.title, quality: 'FLAC', state: 'waiting', note: null }]
        return new Response(null, { status: 204 })
      }
      return json(copy)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <BetterCopyDialog libraryId={1} albumKey={200} album="The Bones of What You Believe" artist="CHVRCHES" onClose={() => {}} />
    </QueryClientProvider>,
  )
  return grabbed
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  copy.upgrades = []
})

it('is called Quality upgrade', () => {
  render(<BetterCopyButton onClick={() => {}} />)
  expect(screen.getByRole('button', { name: 'Quality upgrade' })).toBeInTheDocument()
})

it('offers FLAC when the profile ranks it lower, and says Humpback puts it in place', async () => {
  const grabbed = serve()
  expect(await screen.findByText('Quality upgrade')).toBeInTheDocument()
  fireEvent.click(await screen.findByRole('button', { name: 'Find upgrades' }))
  expect(await screen.findByText(flac.title)).toBeInTheDocument()
  expect(screen.getByText(/ranks some of these lower than MP3-320/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Download' }))
  expect(await screen.findByText('On its way · FLAC')).toBeInTheDocument()
  expect(grabbed).toEqual([{ guid: 'flac', indexer_id: 3, title: flac.title, quality: 'FLAC' }])
})
