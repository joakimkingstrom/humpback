import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { CastSettings } from './CastSettings'

const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { 'content-type': 'application/json' } })
let saved: unknown[] = []
beforeEach(() => {
  saved = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: true, preferences: {} })
      if (path === '/api/cast') return json({ app_id: null, receivers: ['https://music.example.org/cast/receiver.html'] })
      if (path === '/api/admin/cast') {
        const body = (await input.clone().json()) as { app_id: string }
        saved.push(body)
        return json({ app_id: body.app_id, receivers: ['https://music.example.org/cast/receiver.html'] })
      }
      return new Response(null, { status: 404 })
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('says how to register the receiver, and keeps the app id', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CastSettings />
    </QueryClientProvider>,
  )
  const address = (await screen.findByLabelText('The receiver’s address')) as HTMLInputElement
  expect(address.value).toBe('https://music.example.org/cast/receiver.html')
  fireEvent.change(screen.getByLabelText('The Cast application’s ID'), { target: { value: 'a1b2c3d4' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText('Plekstender’s receiver is set up (app A1B2C3D4).')).toBeTruthy()
  expect(saved).toEqual([{ app_id: 'A1B2C3D4' }])
})
