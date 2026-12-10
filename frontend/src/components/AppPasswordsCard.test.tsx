import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { AppPasswordsCard } from './AppPasswordsCard'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

function serve(available: boolean) {
  const passwords = [{ id: 1, name: 'Feishin', created_at: '2026-12-01T10:00:00Z', last_used_at: null, password: null }]
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      calls.push(`${input.method} ${url.pathname}`)
      if (input.method === 'POST') {
        const made = { id: 2, name: (await input.json()).name, created_at: '2026-12-10T10:00:00Z', last_used_at: null }
        passwords.push({ ...made, password: null })
        return json({ ...made, password: 'abcd2345efgh6789ijkl' }, 201)
      }
      if (input.method === 'DELETE') {
        passwords.splice(0, 1)
        return new Response(null, { status: 204 })
      }
      return json({ available, username: 'joakim', passwords })
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AppPasswordsCard />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('makes a password for an app, shows it once with what else to type, and takes one away', async () => {
  const calls = serve(true)
  expect(await screen.findByText('Feishin')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Make a password' })).toBeDisabled()

  fireEvent.change(screen.getByLabelText('Which app it’s for'), { target: { value: 'Symfonium' } })
  fireEvent.click(screen.getByRole('button', { name: 'Make a password' }))
  expect(await screen.findByText('abcd2345efgh6789ijkl')).toBeInTheDocument()
  expect(screen.getByText('joakim')).toBeInTheDocument()
  expect(screen.getByText(window.location.origin)).toBeInTheDocument()
  expect(await screen.findByText('Symfonium')).toBeInTheDocument()

  fireEvent.click(screen.getAllByRole('button', { name: 'Remove' })[0])
  await waitFor(() => expect(screen.queryByText('Feishin')).not.toBeInTheDocument())
  expect(calls).toContain('DELETE /api/app-passwords/1')
})

it('isn’t there without a music folder: other apps would have nothing to play', async () => {
  const calls = serve(false)
  await waitFor(() => expect(calls).toHaveLength(1))
  expect(screen.queryByText('Other apps')).not.toBeInTheDocument()
})
