import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PlexFiles } from './PlexFiles'

let state = { mapped: false, files: 0, tag_editing: false }
let sent: { method: string; path: string; body: unknown }[] = []

beforeEach(() => {
  state = { mapped: false, files: 0, tag_editing: false }
  sent = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      const body = input.method === 'GET' ? null : await input.json().catch(() => null)
      if (input.method !== 'GET') sent.push({ method: input.method, path: url.pathname, body })
      const folder = () => ({
        enabled: false,
        plex_prefix: state.mapped ? '/data/music' : null,
        local_prefix: state.mapped ? '/music' : null,
        plex_root: '/data/music',
        example: null,
        checking: false,
        problem: null,
      })
      const summary = () => ({ ...state, matched: state.files, errors: 0, active: null, last: null })
      if (url.pathname === '/api/libraries/7/artwork/folder') {
        if (input.method === 'PUT') state.mapped = true
        return json(folder())
      }
      if (url.pathname === '/api/libraries/7/files/settings') {
        state.tag_editing = (body as { tag_editing: boolean }).tag_editing
        return json(summary())
      }
      if (url.pathname === '/api/libraries/7/files/scans') return json({ id: 1, status: 'queued' })
      return json(summary())
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('sets up a Plex library’s folder, reads its files and allows changing them', async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PlexFiles libraryId={7} />
    </QueryClientProvider>,
  )
  // Plex's own folder is filled in from its tracks' paths; nothing to read before it's saved.
  expect(await screen.findByLabelText('The music folder as Plex sees it')).toHaveValue('/data/music')
  expect(screen.queryByRole('button', { name: 'Scan the files' })).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('The same folder here'), { target: { value: '/music' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Scan the files' }))
  await vi.waitFor(() => expect(sent.map((s) => `${s.method} ${s.path}`)).toContain('POST /api/libraries/7/files/scans'))
  expect(sent[0].body).toEqual({ enabled: false, plex_prefix: '/data/music', local_prefix: '/music' })
  const allow = screen.getByRole('switch', { name: 'Allow changing these files' })
  expect(allow).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(allow)
  await vi.waitFor(() => expect(allow).toHaveAttribute('aria-checked', 'true'))
})
