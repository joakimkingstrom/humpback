import { QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const player = vi.hoisted(() => ({
  state: { serverId: 1 as number | null, status: 'playing' },
  item: null as Record<string, unknown> | null,
  listeners: new Set<() => void>(),
}))

vi.mock('./engine', () => ({
  getPlayerState: () => player.state,
  current: () => player.item,
  subscribePlayer: (listener: () => void) => {
    player.listeners.add(listener)
    return () => player.listeners.delete(listener)
  },
  toggle: vi.fn(),
  next: vi.fn(),
  previous: vi.fn(),
  moar: vi.fn(),
  setItemRating: vi.fn(),
  showNote: vi.fn(),
  handOver: vi.fn(),
}))

const reloadPlay = vi.hoisted(() => vi.fn(async () => undefined))
vi.mock('../reload', () => ({ reloadPlay }))

const post = vi.hoisted(() => vi.fn())
vi.mock('../api/client', async (actual) => ({
  ...(await actual<typeof import('../api/client')>()),
  api: { POST: post },
}))

import * as engine from './engine'
import { connectNative, nowPlayingForApp } from './native'

const ITEM = {
  item_id: 7,
  rating_key: 70,
  title: 'Still into You',
  artist: 'Paramore',
  album: 'Paramore',
  thumb: '/library/metadata/70/thumb/1',
  user_rating: 8,
}

type Listener = (command: unknown) => void
function fakeBridge(version = 1) {
  const told: unknown[] = []
  const handles: unknown[] = []
  let listener: Listener | null = null
  const native = {
    version,
    handles: (what: unknown) => handles.push(what),
    onHistory: () => () => undefined,
    platform: 'darwin',
    app: '0.1.0',
    nowPlaying: (now: unknown) => told.push(now),
    onCommand: (l: Listener) => {
      listener = l
      return () => (listener = null)
    },
  }
  ;(window as { plekstender?: unknown }).plekstender = { native }
  return { told, handles, send: (command: unknown) => listener?.(command), listening: () => listener !== null }
}

const changed = () => player.listeners.forEach((l) => l())

beforeEach(() => {
  player.state = { serverId: 1, status: 'playing' }
  player.item = { ...ITEM }
  player.listeners.clear()
  vi.clearAllMocks()
})
afterEach(() => {
  delete (window as { plekstender?: unknown }).plekstender
})

describe('the desktop app’s bridge', () => {
  it('does nothing in a browser', () => {
    const stop = connectNative(new QueryClient())
    expect(player.listeners.size).toBe(0)
    stop()
  })

  it('ignores a bridge it doesn’t know', () => {
    ;(window as { plekstender?: unknown }).plekstender = { native: { version: 0 } }
    connectNative(new QueryClient())
    expect(player.listeners.size).toBe(0)
  })

  it('tells the app what’s playing, with the cover’s whole address', () => {
    expect(nowPlayingForApp()).toEqual({
      key: '7',
      title: 'Still into You',
      artist: 'Paramore',
      album: 'Paramore',
      cover: `${location.origin}/api/servers/1/image?path=%2Flibrary%2Fmetadata%2F70%2Fthumb%2F1&size=256`,
      playing: true,
      rating: 8,
    })
    player.item = null
    expect(nowPlayingForApp()).toBeNull()
  })

  it('tells it of changes only', () => {
    const app = fakeBridge()
    const stop = connectNative(new QueryClient())
    expect(app.told).toHaveLength(1)
    changed()
    changed()
    expect(app.told).toHaveLength(1)
    player.state = { serverId: 1, status: 'paused' }
    changed()
    expect(app.told).toHaveLength(2)
    expect(app.told[1]).toMatchObject({ playing: false })
    stop()
    expect(player.listeners.size).toBe(0)
    expect(app.listening()).toBe(false)
  })

  it('does what the app asks', () => {
    const app = fakeBridge()
    connectNative(new QueryClient())
    app.send({ kind: 'play-pause' })
    app.send({ kind: 'next' })
    app.send({ kind: 'previous' })
    app.send({ kind: 'moar' })
    expect(engine.toggle).toHaveBeenCalledOnce()
    expect(engine.next).toHaveBeenCalledOnce()
    expect(engine.previous).toHaveBeenCalledOnce()
    expect(engine.moar).toHaveBeenCalledOnce()
  })

  it('reloads when the app asks, once it’s said it can (bridge 2)', () => {
    const app = fakeBridge(2)
    const stop = connectNative(new QueryClient())
    expect(app.handles).toEqual([['reload']])
    app.send({ kind: 'reload', fully: false })
    app.send({ kind: 'reload', fully: true })
    expect(reloadPlay.mock.calls.map((c) => (c as unknown[])[1])).toEqual([{ fully: false }, { fully: true }])
    stop()
  })

  it('doesn’t say so to an app from before', () => {
    const app = fakeBridge(1)
    const stop = connectNative(new QueryClient())
    expect(app.handles).toEqual([])
    stop()
  })

  it('carries the music on through any other whole-page load in the app', () => {
    fakeBridge(2)
    const stop = connectNative(new QueryClient())
    window.dispatchEvent(new Event('pagehide'))
    expect(engine.handOver).toHaveBeenCalledOnce()
    stop()
    window.dispatchEvent(new Event('pagehide'))
    expect(engine.handOver).toHaveBeenCalledOnce()
  })

  it('rates the track playing', async () => {
    post.mockResolvedValue({ data: {}, response: new Response(null, { status: 200 }) })
    const app = fakeBridge()
    const qc = new QueryClient()
    const invalidate = vi.spyOn(qc, 'invalidateQueries')
    connectNative(qc)
    app.send({ kind: 'rate', stars: 4 })
    await vi.waitFor(() => expect(engine.setItemRating).toHaveBeenCalledWith(70, 8))
    expect(post).toHaveBeenCalledWith('/api/servers/{server_id}/ratings', {
      params: { path: { server_id: 1 } },
      body: { rating_key: 70, rating: 8 },
    })
    expect(invalidate).toHaveBeenCalled()
    expect(engine.showNote).toHaveBeenCalledWith('Still into You: ★★★★')
  })

  it('says so when the rating fails, and won’t rate with nonsense', async () => {
    post.mockResolvedValue({ error: { detail: 'Plex is away' }, response: new Response(null, { status: 502 }) })
    const app = fakeBridge()
    connectNative(new QueryClient())
    app.send({ kind: 'rate', stars: 9 })
    expect(post).not.toHaveBeenCalled()
    app.send({ kind: 'rate', stars: 2 })
    await vi.waitFor(() => expect(engine.showNote).toHaveBeenCalledWith('Couldn’t rate Still into You: Plex is away'))
    expect(engine.setItemRating).not.toHaveBeenCalled()
  })
})
