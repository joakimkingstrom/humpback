import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { LoudnessDialog } from './LoudnessDialog'

vi.mock('../api/hooks', () => ({ usePlayerSettings: () => ({ fade_end_db: -20, fade_start_db: -20 }) }))
const forgot = vi.fn()
vi.mock('../player/engine', () => ({ forgetRamps: (key: number) => forgot(key) }))

const asked: { method: string; path: string }[] = []
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
const measured = (endQuiet: number) => ({
  levels: Array.from({ length: 128 }, () => -12),
  start_ramp: [
    [-40, 0.25],
    [-30, 0.75],
    [0, 1.25],
  ],
  end_ramp: [
    [-45, 0.25],
    [-44, endQuiet - 0.25],
    [-2, endQuiet + 0.25],
  ],
})

beforeEach(() => {
  asked.length = 0
  forgot.mockReset()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      asked.push({ method: input.method, path: url.pathname })
      if (url.pathname.endsWith('/levels/again')) return json(measured(120))
      return json(measured(30))
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('draws a track’s loudness against the quiet levels set, and measures it again', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <LoudnessDialog libraryId={1} itemKey={300} title="Faced With Complete Failure" onClose={() => undefined} />
    </QueryClientProvider>,
  )
  expect(await screen.findByRole('img', { name: /^Along the track: Each of 128 stretches.*−12\.0 dB/ })).toBeInTheDocument()
  expect(screen.getByRole('img', { name: /^Intro: .*Quiet intro \(below −20 dB, the dashed line\): 0\.9 s\./ })).toBeInTheDocument()
  expect(screen.getByRole('img', { name: /^Ending: .*Quiet ending \(below −20 dB, the dashed line\): 30\.0 s\./ })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Measure again' }))
  await waitFor(() => expect(screen.getByRole('img', { name: /^Ending: .*: 120\.0 s\./ })).toBeInTheDocument())
  expect(asked.at(-1)).toEqual({ method: 'POST', path: '/api/libraries/1/player/tracks/300/levels/again' })
  expect(forgot).toHaveBeenCalledWith(300) // (the player asks for its ramps afresh)
})
