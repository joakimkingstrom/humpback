import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ShareDialog } from './ShareDialog'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const made: unknown[] = []

beforeEach(() => {
  made.length = 0
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      if (url === '/api/sharing')
        return json({
          enabled: true,
          can_enable: true,
          addresses: [
            { url: 'http://192.168.1.20:8080', source: 'APP_URL', https: false },
            { url: 'https://music.example.org', source: 'EXTRA_ORIGINS', https: true },
          ],
          address: 'https://music.example.org',
          expiry: '7',
          bandwidth_mb: 2000,
        })
      if (url === '/api/libraries/1/shares') {
        made.push(await input.clone().json())
        return json(
          {
            id: 4,
            token: 'tok-123',
            kind: 'album',
            title: 'OK Computer',
            subtitle: 'Radiohead',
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

it('makes a link at an https address, lasting as long as chosen', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ShareDialog libraryId={1} kind="album" ratingKey={200} title="OK Computer" subtitle="Radiohead" onClose={() => undefined} />
    </QueryClientProvider>,
  )
  expect(await screen.findByText('music.example.org · EXTRA_ORIGINS')).toBeTruthy()
  // (http addresses aren't offered.)
  expect(screen.queryByText(/192\.168/)).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Make the link' }))
  const link = (await screen.findByLabelText('The link')) as HTMLInputElement
  expect(link.value).toBe('https://music.example.org/s/tok-123')
  expect(made).toEqual([{ kind: 'album', rating_key: 200, expiry: '7' }])
  expect(screen.getByRole('button', { name: 'Revoke' })).toBeTruthy()
})
