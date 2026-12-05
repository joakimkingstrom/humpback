import { expect, it, vi } from 'vitest'
import { tvTime, type TvState } from './tv'

const state = (over: Partial<TvState>): TvState => ({
  serverId: 5,
  item: null,
  position: 30,
  duration: 200,
  playing: true,
  sentAt: 1000,
  karaoke: null,
  ...over,
})

it('runs the clock on from the last word while playing, not while paused', () => {
  expect(tvTime(state({}), 1000)).toBe(30)
  expect(tvTime(state({}), 1500)).toBe(30.5)
  expect(tvTime(state({ playing: false }), 5000)).toBe(30)
  expect(tvTime(state({ position: 199.8 }), 9000)).toBe(200) // (not past the end)
  expect(tvTime(null)).toBe(0)
})

it('answers a TV window while it says hello, and stops when it says goodbye', async () => {
  const { serveTvWindow, setTvKaraoke } = await import('./tv')
  const stop = serveTvWindow()
  const tvSide = new BroadcastChannel('plekstender-tv')
  const heard: TvState[] = []
  tvSide.onmessage = (e) => e.data.type === 'state' && heard.push(e.data.state)
  tvSide.postMessage({ type: 'hello' })
  await vi.waitFor(() => expect(heard.length).toBeGreaterThan(0))
  expect(heard.at(-1)).toMatchObject({ item: null, karaoke: null })
  setTvKaraoke({ mode: 'sing', lines: [], byWord: false, nudge: 0.25, size: 1 })
  await vi.waitFor(() => expect(heard.at(-1)?.karaoke).toMatchObject({ mode: 'sing', nudge: 0.25 }))
  tvSide.postMessage({ type: 'bye' })
  await new Promise((r) => setTimeout(r, 50))
  const count = heard.length
  await new Promise((r) => setTimeout(r, 400))
  expect(heard.length).toBe(count) // (no more once it's gone)
  stop()
  tvSide.close()
})

it('shows karaoke or sing-along on the TV when the TV window asks, without opening it here', async () => {
  const { serveTvWindow, openTvWindow, tvWindowGoing } = await import('./tv')
  const tv = await import('./tv')
  const karaoke = await import('./karaoke')
  const stop = serveTvWindow()
  const tvSide = new BroadcastChannel('plekstender-tv')
  const asked: (string | null)[] = []
  const un = { current: () => {} }
  // (Read the TV's mode as the feed does.)
  const { renderHook } = await import('@testing-library/react')
  const hook = renderHook(() => tv.useTvMode())
  un.current = () => hook.unmount()
  tvSide.postMessage({ type: 'karaoke', mode: 'sing' })
  await vi.waitFor(() => expect(hook.result.current.mode).toBe('sing'))
  asked.push(karaoke.karaokeMode())
  tvSide.postMessage({ type: 'karaoke', mode: null })
  await vi.waitFor(() => expect(hook.result.current.mode).toBeNull())
  expect(asked).toEqual([null]) // (karaoke here never opened)
  window.open = vi.fn() as never
  openTvWindow()
  expect(tvWindowGoing()).toBe(true)
  un.current()
  tvSide.close()
  stop()
})
