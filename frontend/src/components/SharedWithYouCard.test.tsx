import { helpOf } from '../test/help'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { SharedWithYouCard } from './SharedWithYouCard'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const offered = {
  id: 2,
  server: 'Away',
  name: 'Anna’s music',
  accepted: false,
  offered_at: '2026-12-10T10:00:00Z',
  artists: 0,
  albums: 0,
  tracks: 0,
  doubles: 0,
  synced_at: null,
  problem: null,
  analysed: 0,
  analysis_note: null,
}
const fetched = {
  ...offered,
  accepted: true,
  artists: 40,
  albums: 120,
  tracks: 1500,
  doubles: 30,
  analysed: 1400,
  synced_at: new Date().toISOString(),
}

function serve(first: unknown[]) {
  let libraries = first
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      calls.push(call)
      if (call === 'POST /api/shared-libraries/2/accept') libraries = [{ ...offered, accepted: true }]
      if (call === 'POST /api/shared-libraries/refresh') libraries = [fetched]
      if (call === 'DELETE /api/shared-libraries/2') libraries = [offered]
      if (call === 'POST /api/shared-libraries/9/accept')
        return json({ detail: 'You have 10 shared libraries, the most. Leave one first.' }, 409)
      return json({ libraries, most: 10 })
    }),
  )
  const shown = render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SharedWithYouCard />
    </QueryClientProvider>,
  )
  return { calls, shown }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('is nowhere while nothing is shared with you', async () => {
  const { calls, shown } = serve([])
  await waitFor(() => expect(calls).toContain('GET /api/shared-libraries'))
  expect(shown.container).toBeEmptyDOMElement()
})

it('adds an offered library, shows it once fetched, and takes it out again', async () => {
  const { calls } = serve([offered])
  expect(await screen.findByText('Away')).toBeInTheDocument()
  expect(screen.getByText('Anna’s music')).toBeInTheDocument()
  expect(screen.getByText(/Shared with you\. Add it/)).toBeInTheDocument()
  expect(await helpOf('Shared with you')).toMatch(/their server sees which tracks you play/)

  fireEvent.click(screen.getByRole('button', { name: 'Add to my library' }))
  expect(await screen.findByText(/Loading\. Its music appears/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Check again' }))
  expect(await screen.findByText(/1,500 tracks on 120 albums \(30 you already have: yours are played\)/)).toBeInTheDocument()

  expect(screen.getByText(/1,400 with their sound analysed/)).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
  const dialog = await screen.findByRole('dialog', { name: 'Remove Away’s music from your library?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }))
  expect(await screen.findByText(/Shared with you\. Add it/)).toBeInTheDocument()
  expect(calls).toContain('DELETE /api/shared-libraries/2')
})

it('says why a library couldn’t be added or reached', async () => {
  serve([
    { ...offered, id: 9 },
    { ...fetched, id: 3, name: 'Bo’s music', problem: 'Away couldn’t be reached.', analysed: 0, analysis_note: 'Another version.' },
  ])
  expect(await screen.findByText('Another version.')).toBeInTheDocument()
  expect(await screen.findByText('Away couldn’t be reached.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Add to my library' }))
  expect(await screen.findByText(/10 shared libraries, the most/)).toBeInTheDocument()
})
