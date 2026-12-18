import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { SignedInCard } from './SignedInCard'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('lists where you’re signed in, this one first, and signs the phone out', async () => {
  const sessions = [
    {
      key: 'aaaaaaaaaaaaaaaa',
      device: 'Safari on Mac',
      signed_in_at: '2026-12-10T10:00:00Z',
      last_used_at: '2026-12-18T09:00:00Z',
      current: true,
    },
    {
      key: 'bbbbbbbbbbbbbbbb',
      device: 'The iPhone app',
      signed_in_at: '2026-12-17T10:00:00Z',
      last_used_at: '2026-12-18T08:00:00Z',
      current: false,
    },
  ]
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      calls.push(`${input.method} ${path}`)
      if (input.method === 'DELETE') {
        sessions.splice(1, 1)
        return new Response(null, { status: 204 })
      }
      return json(sessions)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SignedInCard />
    </QueryClientProvider>,
  )
  const here = (await screen.findByText('Safari on Mac')).closest('li')!
  expect(within(here).getByText('This one')).toBeInTheDocument()
  expect(within(here).queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()

  const phone = screen.getByText('The iPhone app').closest('li')!
  fireEvent.click(within(phone).getByRole('button', { name: 'Sign out' }))
  await waitFor(() => expect(screen.queryByText('The iPhone app')).not.toBeInTheDocument())
  expect(calls).toContain('DELETE /api/auth/sessions/bbbbbbbbbbbbbbbb')
})
