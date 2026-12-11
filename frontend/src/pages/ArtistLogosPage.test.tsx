import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ArtistLogosPage } from './ArtistLogosPage'

const json = (body: unknown, status = 200) =>
  new Response(body === null ? null : JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function serve(owner = true) {
  const calls: { call: string; body: unknown }[] = []
  let chosen: string | null = null
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(new URL(String(input), 'http://localhost'), init)
      const url = new URL(request.url)
      const call = `${request.method} ${url.pathname}`
      const text = request.method === 'GET' ? '' : await request.text()
      calls.push({ call, body: text.startsWith('{') ? JSON.parse(text) : text })
      if (url.pathname === '/api/servers')
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: owner,
            approved: true,
            connection_kind: 'local',
            music_section_keys: ['3'],
          },
        ])
      if (url.pathname === '/api/servers/1/library/artists')
        return json({ items: url.searchParams.get('q') === 'port' ? [{ rating_key: 99, title: 'Portishead' }] : [], total: 1 })
      if (call === 'GET /api/servers/1/library/artists/99/fanart/logo/choices')
        return json({
          choices: [
            { id: '11', likes: 9 },
            { id: '12', likes: 1 },
          ],
          chosen,
          note: null,
        })
      if (call === 'PUT /api/servers/1/library/artists/99/fanart/logo') {
        chosen = JSON.parse(text).id
        return json(null, 204)
      }
      if (call === 'POST /api/servers/1/library/artists/99/fanart/logo')
        return json({ detail: 'That picture’s background isn’t see-through, so it can’t be a logo.' }, 422)
      if (call === 'DELETE /api/servers/1/library/artists/99/fanart/logo') {
        chosen = null
        return json(null, 204)
      }
      if (call === 'GET /api/servers/1/library/artists/99/fanart/background/choices') return json({ choices: [], chosen: null, note: null })
      return json([])
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ArtistLogosPage />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('finds an artist, chooses a logo, says why an upload won’t do, and goes back', async () => {
  const calls = serve()
  fireEvent.change(await screen.findByPlaceholderText('Search your artists'), { target: { value: 'port' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Portishead' }))
  // The header picture first: nothing on fanart.tv for it here, so an upload is offered.
  expect(await screen.findByText('fanart.tv has no header picture for this artist. You can upload one.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Logo' }))
  expect(await screen.findByText(/The most liked one on fanart.tv, chosen by itself/)).toBeInTheDocument()
  expect(screen.getByRole('img', { name: 'Portishead’s logo' }).getAttribute('src')).toMatch(
    /^\/api\/servers\/1\/library\/artists\/99\/fanart\/logo\?v=/,
  )
  expect(screen.queryByRole('button', { name: 'Back to the most liked' })).toBeNull()

  const other = screen.getByRole('button', { name: 'Logo 12, 1 like' })
  expect(other).toHaveAttribute('aria-pressed', 'false')
  fireEvent.click(other)
  expect(await screen.findByText('One you chose.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Logo 12, 1 like' })).toHaveAttribute('aria-pressed', 'true')
  expect(calls.find((c) => c.call.startsWith('PUT'))?.body).toEqual({ id: '12' })

  fireEvent.change(screen.getByLabelText('Upload a logo'), { target: { files: [new File(['x'], 'logo.png', { type: 'image/png' })] } })
  expect(await screen.findByText(/isn’t see-through/)).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Back to the most liked' }))
  expect(await screen.findByText(/The most liked one on fanart.tv, chosen by itself/)).toBeInTheDocument()
})

it('is the owner’s to choose', async () => {
  serve(false)
  expect(await screen.findByText('Only the server’s owner chooses the artists’ headers.')).toBeInTheDocument()
})
