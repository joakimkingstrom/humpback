import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ServiceSwitch, Sources } from './ServiceSwitch'
import { Card } from './ui'

let services: { id: string; configured: boolean; enabled: boolean }[]
let puts: { path: string; body: unknown }[]

beforeEach(() => {
  services = [
    { id: 'fanart', configured: true, enabled: true },
    { id: 'tidal', configured: false, enabled: true },
  ]
  puts = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (input.method === 'PUT') {
        const body = await input.json()
        puts.push({ path, body })
        const id = path.split('/').pop()
        services = services.map((s) => (s.id === id ? { ...s, enabled: body.enabled } : s))
      }
      return new Response(JSON.stringify(services), { headers: { 'content-type': 'application/json' } })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = (fixed = true) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Sources
        what="to find covers"
        fixed={fixed ? <Card title="Default sources">Always there.</Card> : undefined}
        sources={[
          {
            id: 'fanart',
            name: 'fanart.tv',
            about: 'Logos.',
            card: (
              <Card title="fanart.tv" action={<ServiceSwitch id="fanart" name="fanart.tv" />}>
                Its key.
              </Card>
            ),
          },
          { id: 'tidal', name: 'Tidal', about: 'Covers.', card: <Card title="Tidal">Its app.</Card> },
        ]}
      />
    </QueryClientProvider>,
  )

it('shows the sources that are set up, and offers the rest under Add new source', async () => {
  show()
  expect(await screen.findByRole('heading', { name: 'fanart.tv' })).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Default sources' })).toBeInTheDocument()
  // Tidal isn't set up: no card for it, until it's added.
  expect(screen.queryByRole('heading', { name: 'Tidal' })).toBeNull()
  const add = screen.getByRole('heading', { name: 'Add new source' }).closest('section')!
  expect(within(add).getByText('Covers.')).toBeInTheDocument()
  fireEvent.click(within(add).getByRole('button', { name: 'Add Tidal' }))
  expect(screen.getByRole('heading', { name: 'Tidal' })).toBeInTheDocument()
  // Nothing left to add: the card stays, and says so.
  expect(screen.getByRole('heading', { name: 'Add new source' })).toBeInTheDocument()
  expect(screen.getByText('Every available source has been added.')).toBeInTheDocument()
})

it('switches a source off without removing what’s set for it', async () => {
  show()
  const on = await screen.findByRole('switch', { name: 'Use fanart.tv' })
  expect(on).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(on)
  await waitFor(() => expect(puts).toEqual([{ path: '/api/admin/services/fanart', body: { enabled: false } }]))
  await waitFor(() => expect(screen.getByRole('switch', { name: 'Use fanart.tv' })).toHaveAttribute('aria-checked', 'false'))
  // (Still listed as a source that's set up.)
  expect(screen.getByRole('heading', { name: 'fanart.tv' })).toBeInTheDocument()
})

it('has only Add new source when nothing is set up and nothing is always there', async () => {
  services = services.map((s) => ({ ...s, configured: false }))
  show(false)
  const add = (await screen.findByRole('heading', { name: 'Add new source' })).closest('section')!
  expect(
    within(add)
      .getAllByRole('button')
      .map((b) => b.getAttribute('aria-label')),
  ).toEqual(['Add fanart.tv', 'Add Tidal'])
  expect(screen.queryByRole('switch')).toBeNull()
})

it('goes by a source’s own settings where it has them, the add card on the left till one is added', async () => {
  const { container } = render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Sources
        what="to look the library up with"
        below={<Card title="Biographies">Below.</Card>}
        sources={[
          {
            id: 'musicbrainz',
            name: 'MusicBrainz',
            about: 'Releases.',
            card: <Card title="MusicBrainz contact">Its contact.</Card>,
            configured: false,
          },
          { id: 'covers', name: 'SecondHandSongs', about: 'Covers.', card: <Card title="Cover tracks">On.</Card>, configured: false },
        ]}
      />
    </QueryClientProvider>,
  )
  const headings = (column: Element) =>
    within(column as HTMLElement)
      .queryAllByRole('heading')
      .map((h) => h.textContent)
  const columns = () => Array.from(container.firstElementChild!.children)
  // Nothing set up: no cards, the add card on the left, what's below on the right.
  const add = (await screen.findByRole('heading', { name: 'Add new source' })).closest('section')!
  expect(screen.queryByRole('heading', { name: 'MusicBrainz contact' })).toBeNull()
  expect(columns().map(headings)).toEqual([['Add new source'], ['Biographies']])
  fireEvent.click(within(add).getByRole('button', { name: 'Add MusicBrainz' }))
  // One added: its card on the left, the add card moved right, above what's below.
  expect(columns().map(headings)).toEqual([['MusicBrainz contact'], ['Add new source', 'Biographies']])
  expect(screen.getByRole('button', { name: 'Add SecondHandSongs' })).toBeInTheDocument()
})
