import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const item = {
  item_id: 90,
  item_key: 300,
  title: 'Lighthouse',
  artist: 'Saltwater Choir',
  album: 'Low Tide Songs',
  album_item_key: 200,
  artist_item_key: 100,
  duration_ms: 235_000,
  thumb: null,
  codec: 'flac',
  container: 'flac',
  bitrate: 900,
  sampling_rate: 44100,
  bit_depth: 16,
  loudness: -9,
  gain: -3,
  peak: 1,
  start_ramp: [],
  end_ramp: [],
}
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let calls: string[] = []
/** What the iPhone app is on, where it isn't what it usually is. */
let elsewhere: Record<string, unknown> = {}
type Answer = {
  failed: string | null
  timeline: { state: string; item_id: number; volume?: number; muted?: boolean; can_start?: boolean } | null
}
/** What each command's done said (by the command's id). */
let answered: Record<number, Answer> = {}
/** Whom this player took over from. */
let tookOver: string[] = []
/** What the line says, after its first word. */
let line = 'id: 7\nevent: command\ndata: {"id":7,"command":"pause","by":"Humpback on Studio Mac","take_over":true}\n\n'

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  calls = []
  elsewhere = {}
  answered = {}
  tookOver = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string, init?: RequestInit) => {
      const url = new URL(typeof input === 'string' ? input : input.url)
      calls.push(`${typeof input === 'string' ? (init?.method ?? 'GET') : input.method} ${url.pathname}${url.search}`)
      if (url.pathname === '/api/libraries')
        return json([
          {
            id: 1,
            machine_identifier: 'x',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
            last_connected_at: null,
          },
        ])
      if (url.pathname.endsWith('/player/elsewhere'))
        return json([
          {
            player: 'iphone-1',
            client: 'Humpback iOS v. 0.4',
            playing: true,
            queue_id: 9,
            item_id: 90,
            item_key: 300,
            title: 'Lighthouse',
            artist: 'Saltwater Choir',
            album: 'Low Tide Songs',
            thumb: null,
            position_ms: 84_000,
            duration_ms: 235_000,
            reported_at: new Date().toISOString(),
            ...elsewhere,
          },
        ])
      if (url.pathname.endsWith('/timeline')) return json({ queue_version: 1, commands: [] })
      if (url.pathname.endsWith('/done') && typeof input !== 'string')
        answered[Number(url.pathname.split('/').at(-2))] = await input.clone().json()
      if (url.pathname.endsWith('/take-over') && typeof input !== 'string') tookOver.push((await input.clone().json()).player)
      if (url.pathname.endsWith('/take-over') || url.pathname.endsWith('/done')) return new Response(null, { status: 204 })
      if (url.pathname.endsWith('/player/line'))
        return new Response(`retry: 3000\n\n: still here\n\n${line}`, { headers: { 'content-type': 'text/event-stream' } })
      if (url.pathname.includes('/queues/9'))
        return json({
          queue_id: 9,
          version: 1,
          selected_item_id: 90,
          total: 2,
          shuffled: false,
          items: [item, { ...item, item_id: 91, item_key: 301, title: 'Tidewater' }],
        })
      return new Response('{}', { status: 404 })
    }),
  )
  const playing = new WeakSet<HTMLMediaElement>()
  HTMLMediaElement.prototype.play = vi.fn(function (this: HTMLMediaElement) {
    playing.add(this)
    this.dispatchEvent(new Event('playing'))
    return Promise.resolve()
  })
  // (As in a browser: audio that plays says it's paused a moment later.)
  HTMLMediaElement.prototype.pause = vi.fn(function (this: HTMLMediaElement) {
    if (playing.delete(this)) queueMicrotask(() => this.dispatchEvent(new Event('pause')))
  })
  HTMLMediaElement.prototype.canPlayType = vi.fn(() => 'probably') as never
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function show(path = '/play') {
  const { NowPlayingBar } = await import('./NowPlayingBar')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <NowPlayingBar />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('offers what the iPhone app is on, and carries on with it here: the same queue, from its place', async () => {
  await show()
  expect(await screen.findByText('Carry on from the iPhone app')).toBeInTheDocument()
  expect(screen.getByText('Lighthouse')).toBeInTheDocument()
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Carry on here' })))
  const engine = await import('../player/engine')
  expect(calls.some((c) => c.startsWith('GET /api/libraries/1/player/queues/9?') && c.includes('center=90'))).toBe(true)
  expect(engine.getPlayerState().queueId).toBe(9)
  expect(engine.current()?.item_id).toBe(90)
  expect(engine.getPlayerState().position).toBeCloseTo(84, 0)
  // (The iPhone app is told to pause, and to stop once this plays.)
  expect(calls).toContain('POST /api/libraries/1/player/take-over')
  // (Playing here now: nothing to offer.)
  expect(screen.queryByText('Carry on from the iPhone app')).toBeNull()
})

it('Not now: gone until that player moves on to another track', async () => {
  await show()
  fireEvent.click(await screen.findByRole('button', { name: 'Not now' }))
  expect(screen.queryByText('Carry on from the iPhone app')).toBeNull()
  expect(localStorage.getItem('humpback-elsewhere-declined')).toBe('iphone-1 9 90')
})

it('is beside the button for your other players while nothing plays, and the bar comes for it outside Play too', async () => {
  await show('/library/artists')
  const offer = await screen.findByRole('region', { name: 'Lighthouse, Saltwater Choir: carry on from the iPhone app' })
  expect(screen.getByRole('region', { name: 'Nothing playing' })).toContainElement(offer)
  expect(document.documentElement.style.getPropertyValue('--np-bottom')).toBe('76px')
  // (The button's list doesn't say it twice.)
  fireEvent.click(screen.getByRole('button', { name: 'Playing on' }))
  expect(screen.getByRole('menu', { name: 'Playing on' })).not.toHaveTextContent('Lighthouse')
  fireEvent.click(screen.getByRole('button', { name: 'Playing on' }))
  // (Turned down: the bar goes too.)
  fireEvent.click(screen.getByRole('button', { name: 'Not now' }))
  expect(screen.queryByRole('region')).toBeNull()
  expect(document.documentElement.style.getPropertyValue('--np-bottom')).toBe('0px')
})

it('with something paused, lights the button up and is first in its list; the paused track stays as it is', async () => {
  const engine = await carriedOn()
  const button = () => screen.getByRole('button', { name: 'Playing on' })
  expect(button()).not.toHaveClass('text-accent')
  await act(async () => engine.toggle())
  expect(engine.getPlayerState().status).toBe('paused')
  // (Played on the iPhone since, on another track.)
  localStorage.setItem('humpback-played-here', '0')
  elsewhere = { item_id: 91, item_key: 301, title: 'Tidewater' }
  await act(async () => void window.dispatchEvent(new Event('visibilitychange')))
  await vi.waitFor(() => expect(button()).toHaveClass('text-accent'))
  expect(screen.queryByText('Tidewater')).toBeNull()
  expect(screen.getByRole('slider', { name: 'Rate Lighthouse' })).toBeInTheDocument()

  fireEvent.click(button())
  const list = screen.getByRole('menu', { name: 'Playing on' })
  expect(list).toContainElement(screen.getByRole('region', { name: 'Tidewater, Saltwater Choir: carry on from the iPhone app' }))
  // (Turned down: the list closes, and the button's as it was.)
  fireEvent.click(screen.getByRole('button', { name: 'Not now' }))
  expect(screen.queryByRole('menu')).toBeNull()
  expect(button()).not.toHaveClass('text-accent')
})

async function carriedOn() {
  await show()
  await act(async () => fireEvent.click(await screen.findByRole('button', { name: 'Carry on here' })))
  return import('../player/engine')
}

const pause = (id: number) => ({ id, command: 'pause' as const, by: 'Humpback on Sam’s iPhone', take_over: true })

it('told by the player that carried on: pauses with a word, stops, and says each is done once', async () => {
  const engine = await carriedOn()
  vi.mocked(HTMLMediaElement.prototype.pause).mockClear()
  act(() => engine.told([pause(5)]))
  await vi.waitFor(() => expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled())
  expect(engine.getPlayerState().note).toBe('Humpback on Sam’s iPhone carried on from here')
  // (Told again, on the line and in the timeline's answer: once is enough.)
  act(() => engine.told([pause(5)]))
  await vi.waitFor(() => expect(calls.filter((c) => c === 'POST /api/libraries/1/player/commands/5/done')).toHaveLength(1))

  const playedHere = localStorage.getItem('humpback-played-here')
  act(() => engine.told([{ id: 6, command: 'stop', by: 'Humpback on Sam’s iPhone', take_over: false }]))
  await vi.waitFor(() => expect(engine.getPlayerState().status).toBe('idle'))
  expect(engine.getPlayerState().items).toEqual([])
  // (Offered back here: stopping wasn't playing here.)
  expect(localStorage.getItem('humpback-played-here')).toBe(playedHere)
  await vi.waitFor(() => expect(calls).toContain('POST /api/libraries/1/player/commands/6/done'))
})

it('hears on its line', async () => {
  const engine = await carriedOn()
  const { followLine } = await import('../player/commands')
  const letGo = followLine()
  try {
    await vi.waitFor(() => expect(calls).toContain('GET /api/libraries/1/player/line?can_start=true'))
    await vi.waitFor(() => expect(engine.getPlayerState().note).toBe('Humpback on Studio Mac carried on from here'))
    await vi.waitFor(() => expect(calls).toContain('POST /api/libraries/1/player/commands/7/done'))
  } finally {
    letGo()
  }
})

// --- told by a remote -----------------------------------------------------------------------

const told = (id: number, command: string, args: Record<string, unknown> = {}) =>
  ({ id, command, by: 'Firefox · macOS', by_player: 'firefox-1', take_over: false, ...args }) as never

async function answer(engine: typeof import('../player/engine'), c: never, libraryId?: number): Promise<Answer> {
  const id = (c as { id: number }).id
  act(() => engine.told([c], libraryId))
  await vi.waitFor(() => expect(answered[id]).toBeDefined())
  return answered[id]
}

it('told by a remote: does each, and answers with what it does now', async () => {
  const engine = await carriedOn()
  expect(await answer(engine, told(10, 'pause'))).toMatchObject({ failed: null, timeline: { state: 'paused', item_id: 90 } })
  expect(engine.getPlayerState().note).toBe('Controlled from Firefox on macOS')
  expect(await answer(engine, told(11, 'play'))).toMatchObject({ failed: null, timeline: { state: 'playing', can_start: true } })
  expect((await answer(engine, told(12, 'next'))).timeline?.item_id).toBe(91)
  expect((await answer(engine, told(13, 'previous'))).timeline?.item_id).toBe(90)
  await answer(engine, told(14, 'seek', { ms: 60_000 }))
  expect(engine.getPlayerState().position).toBe(60)
  expect((await answer(engine, told(15, 'volume', { level: 0.3, muted: true }))).timeline).toMatchObject({ volume: 0.3, muted: true })
  expect([engine.getPlayerState().volume, engine.getPlayerState().muted]).toEqual([0.3, true])
  expect((await answer(engine, told(16, 'jump', { item_id: 91 }))).timeline?.item_id).toBe(91)
  // (Its queue changed elsewhere: read again.)
  const reads = calls.filter((c) => c.startsWith('GET /api/libraries/1/player/queues/9')).length
  await answer(engine, told(17, 'queue', { queue_id: 9, version: 2 }))
  expect(calls.filter((c) => c.startsWith('GET /api/libraries/1/player/queues/9')).length).toBeGreaterThan(reads)
  expect((await answer(engine, told(18, 'jump', { item_id: 999 }))).failed).toBe('not in the queue')
})

it('told to play with nothing loaded: says so', async () => {
  const engine = await import('../player/engine')
  expect(await answer(engine, told(20, 'play'), 1)).toEqual({ failed: 'nothing loaded', timeline: null })
})

it('the music moved here: carries on, and takes over from the one that sent it', async () => {
  const engine = await import('../player/engine')
  const said = await answer(engine, told(21, 'carry_on', { queue_id: 9, item_id: 91, ms: 30_000, playing: true }), 1)
  expect(said).toMatchObject({ failed: null, timeline: { state: 'playing', item_id: 91 } })
  expect(engine.getPlayerState().position).toBeCloseTo(30, 0)
  expect(tookOver).toEqual(['firefox-1'])
})

it('something new to play here: plays it, and the one that sent it plays on', async () => {
  const engine = await import('../player/engine')
  const said = await answer(engine, told(23, 'carry_on', { queue_id: 9, item_id: 90, ms: 0, playing: true, moved: false }), 1)
  expect(said).toMatchObject({ failed: null, timeline: { state: 'playing', item_id: 90 } })
  expect(tookOver).toEqual([])
})

it('a tab nobody has clicked: says it needs a click, and the music stays where it was', async () => {
  HTMLMediaElement.prototype.play = vi.fn(() => Promise.reject(new DOMException('Not allowed', 'NotAllowedError')))
  const engine = await import('../player/engine')
  const said = await answer(engine, told(22, 'carry_on', { queue_id: 9, item_id: 90, ms: 0, playing: true }), 1)
  expect(said).toMatchObject({ failed: 'needs a click', timeline: { state: 'paused' } })
  expect(tookOver).toEqual([])
})
