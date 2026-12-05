import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { CastSettings } from './CastSettings'

const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { 'content-type': 'application/json' } })
const RECEIVERS = ['https://music.example.org/cast/receiver.html']
const HOSTED = 'https://plekstender.com/cast/receiver.html'
let saved: unknown[] = []
beforeEach(() => {
  saved = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: true, preferences: {} })
      if (path === '/api/cast')
        return json({
          app_id: 'ABCDEF01',
          receiver: 'plekstender',
          own_app_id: null,
          hosted: HOSTED,
          hosted_ready: true,
          receivers: RECEIVERS,
        })
      if (path === '/api/admin/cast') {
        const body = (await input.clone().json()) as { receiver: string; app_id: string | null }
        saved.push(body)
        const app = body.receiver === 'own' ? body.app_id : body.receiver === 'plekstender' ? 'ABCDEF01' : null
        return json({
          app_id: app,
          receiver: body.receiver,
          own_app_id: body.app_id,
          hosted: HOSTED,
          hosted_ready: true,
          receivers: RECEIVERS,
        })
      }
      return new Response(null, { status: 404 })
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CastSettings />
    </QueryClientProvider>,
  )

it('uses plekstender.com’s receiver by default, and says what it depends on', async () => {
  show()
  expect(await screen.findByText('plekstender.com/cast/receiver.html')).toBeTruthy()
  expect(screen.getByText(/its uptime can’t be guaranteed/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Google’s' }))
  expect(await screen.findByText(/Google’s default receiver plays the music/)).toBeTruthy()
  expect(saved).toEqual([{ receiver: 'google', app_id: null }])
})

it('says how to register your own receiver, and keeps its app id', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Your own' }))
  const address = (await screen.findByLabelText('The receiver’s address')) as HTMLInputElement
  expect(address.value).toBe(RECEIVERS[0])
  expect(saved).toEqual([]) // (not chosen until it has its ID)
  fireEvent.change(screen.getByLabelText('The Cast application’s ID'), { target: { value: 'a1b2c3d4' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText('Your receiver is set up (app A1B2C3D4).')).toBeTruthy()
  expect(saved).toEqual([{ receiver: 'own', app_id: 'A1B2C3D4' }])
})
