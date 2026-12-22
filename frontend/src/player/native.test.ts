import { QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const player = vi.hoisted(() => ({
  state: { libraryId: 1 as number | null, status: 'playing' },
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
  item_key: 70,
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
  const colours: unknown[] = []
  let listener: Listener | null = null
  const native = {
    version,
    titleBar: { left: 84, right: 0 },
    colours: (c: unknown) => colours.push(c),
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
  ;(window as { humpback?: unknown }).humpback = { native }
  return {
    told,
    handles,
    colours,
    send: (command: unknown) => listener?.(command),
    listening: () => listener !== null,
  }
}

const changed = () => player.listeners.forEach((l) => l())

beforeEach(() => {
  player.state = { libraryId: 1, status: 'playing' }
  player.item = { ...ITEM }
  player.listeners.clear()
  vi.clearAllMocks()
})
afterEach(() => {
  delete (window as { humpback?: unknown }).humpback
})

describe('the desktop app’s bridge', () => {
  it('does nothing in a browser', () => {
    const stop = connectNative(new QueryClient())
    expect(player.listeners.size).toBe(0)
    stop()
  })

  it('ignores a bridge it doesn’t know', () => {
    ;(window as { humpback?: unknown }).humpback = { native: { version: 0 } }
    connectNative(new QueryClient())
    expect(player.listeners.size).toBe(0)
  })

  it('tells the app what’s playing, with the cover’s whole address', () => {
    expect(nowPlayingForApp()).toEqual({
      key: '7',
      title: 'Still into You',
      artist: 'Paramore',
      album: 'Paramore',
      cover: `${location.origin}/api/libraries/1/image?path=%2Flibrary%2Fmetadata%2F70%2Fthumb%2F1&size=256`,
      playing: true,
      rating: 8,
      scale: 'half',
      like: 6,
    })
    expect(nowPlayingForApp({ scale: 'thumbs', like: 8 })).toMatchObject({ scale: 'thumbs', like: 8 })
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
    player.state = { libraryId: 1, status: 'paused' }
    changed()
    expect(app.told).toHaveLength(2)
    expect(app.told[1]).toMatchObject({ playing: false })
    stop()
    expect(player.listeners.size).toBe(0)
    expect(app.listening()).toBe(false)
  })

  it('tells it how the person rates, and when that changes (bridge 6)', () => {
    const app = fakeBridge(6)
    const qc = new QueryClient()
    qc.setQueryData(['me'], { preferences: { ratings: { scale: 'whole', like: 8 } } })
    const stop = connectNative(qc)
    expect(app.told[0]).toMatchObject({ scale: 'whole', like: 8 })
    qc.setQueryData(['me'], { preferences: { ratings: { scale: 'thumbs', like: 10 } } })
    expect(app.told).toHaveLength(2)
    expect(app.told[1]).toMatchObject({ scale: 'thumbs', like: 10 })
    qc.setQueryData(['me'], { preferences: { ratings: { scale: 'thumbs', like: 10 } } })
    expect(app.told).toHaveLength(2)
    stop()
    document.documentElement.classList.remove('app-title-bar')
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

  it('draws the window’s title bar as its header, in its colours (bridge 3)', async () => {
    vi.useFakeTimers()
    const app = fakeBridge(3)
    document.body.style.background = 'rgb(11, 28, 44)'
    document.body.style.color = 'rgb(234, 244, 244)'
    const stop = connectNative(new QueryClient())
    const root = document.documentElement
    expect(app.handles).toEqual([['reload', 'titlebar']])
    expect(root.classList.contains('app-title-bar')).toBe(true)
    expect(root.style.getPropertyValue('--app-bar-left')).toBe('84px')
    expect(app.colours).toEqual([{ background: 'rgb(11, 28, 44)', text: 'rgb(234, 244, 244)' }])
    // (A new colour, from the next track's cover: the app hears it once it's settled.)
    document.body.style.background = 'rgb(40, 20, 30)'
    root.classList.add('cover-colours')
    await Promise.resolve()
    vi.advanceTimersByTime(2500)
    expect(app.colours).toHaveLength(1)
    vi.advanceTimersByTime(100)
    expect(app.colours[1]).toEqual({ background: 'rgb(40, 20, 30)', text: 'rgb(234, 244, 244)' })
    stop()
    expect(root.classList.contains('app-title-bar')).toBe(false)
    expect(root.style.getPropertyValue('--app-bar-left')).toBe('')
    root.classList.remove('cover-colours')
    document.body.removeAttribute('style')
    vi.useRealTimers()
  })

  it('leaves the title bar be with an app from before', () => {
    const app = fakeBridge(2)
    const stop = connectNative(new QueryClient())
    expect(app.handles).toEqual([['reload']])
    expect(document.documentElement.classList.contains('app-title-bar')).toBe(false)
    expect(app.colours).toEqual([])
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
    expect(post).toHaveBeenCalledWith('/api/libraries/{library_id}/ratings', {
      params: { path: { library_id: 1 } },
      body: { item_key: 70, rating: 8 },
    })
    expect(invalidate).toHaveBeenCalled()
    expect(engine.showNote).toHaveBeenCalledWith('Still into You: ★★★★')
  })

  it('rates with a half star or a like, as the person rates (bridge 6)', async () => {
    post.mockResolvedValue({ data: {}, response: new Response(null, { status: 200 }) })
    const app = fakeBridge(6)
    const qc = new QueryClient()
    const stop = connectNative(qc)
    app.send({ kind: 'rate', stars: 4, rating: 7 })
    await vi.waitFor(() => expect(engine.setItemRating).toHaveBeenCalledWith(70, 7))
    expect(engine.showNote).toHaveBeenCalledWith('Still into You: ★★★½')
    qc.setQueryData(['me'], { preferences: { ratings: { scale: 'thumbs', like: 8 } } })
    app.send({ kind: 'rate', stars: 4, rating: 8 })
    await vi.waitFor(() => expect(engine.showNote).toHaveBeenLastCalledWith('Still into You: liked'))
    app.send({ kind: 'rate', stars: 1, rating: 2 })
    await vi.waitFor(() => expect(engine.showNote).toHaveBeenLastCalledWith('Still into You: disliked'))
    stop()
    document.documentElement.classList.remove('app-title-bar')
  })

  it('says it can undo a shortcut’s rating (bridge 5)', () => {
    const app = fakeBridge(5)
    const stop = connectNative(new QueryClient())
    expect(app.handles).toEqual([['reload', 'titlebar', 'undo-rating']])
    stop()
    document.documentElement.classList.remove('app-title-bar')
  })

  it('undoes a shortcut’s rating once, when the app asks', async () => {
    post.mockImplementation(async (path: string) =>
      path.endsWith('/undo')
        ? { data: { item_key: 70, item_type: 'track', user_rating: 9 }, response: new Response(null, { status: 200 }) }
        : { data: {}, response: new Response(null, { status: 200 }) },
    )
    const app = fakeBridge(5)
    const stop = connectNative(new QueryClient())
    app.send({ kind: 'rate', stars: 1, id: 3 })
    await vi.waitFor(() => expect(engine.setItemRating).toHaveBeenCalledWith(70, 2))
    // (The next track's playing by now: the one rated is put back all the same.)
    player.item = { ...ITEM, item_id: 8, item_key: 80, title: 'Pool' }
    app.send({ kind: 'undo-rating', id: 3 })
    await vi.waitFor(() => expect(engine.setItemRating).toHaveBeenCalledWith(70, 9))
    expect(post).toHaveBeenLastCalledWith('/api/libraries/{library_id}/ratings/{item_key}/undo', {
      params: { path: { library_id: 1, item_key: 70 } },
    })
    expect(engine.showNote).toHaveBeenLastCalledWith('Still into You: back to ★★★★½')
    app.send({ kind: 'undo-rating', id: 3 })
    app.send({ kind: 'undo-rating', id: 99 })
    await Promise.resolve()
    expect(post).toHaveBeenCalledTimes(2)
    stop()
    document.documentElement.classList.remove('app-title-bar')
  })

  it('says so when the rating fails, and won’t rate with nonsense', async () => {
    post.mockResolvedValue({ error: { detail: 'Plex is away' }, response: new Response(null, { status: 502 }) })
    const app = fakeBridge()
    connectNative(new QueryClient())
    app.send({ kind: 'rate', stars: 9 })
    app.send({ kind: 'rate', stars: 4, rating: 11 })
    app.send({ kind: 'rate', stars: 4, rating: 3.5 })
    expect(post).not.toHaveBeenCalled()
    app.send({ kind: 'rate', stars: 2 })
    await vi.waitFor(() => expect(engine.showNote).toHaveBeenCalledWith('Couldn’t rate Still into You: Plex is away'))
    expect(engine.setItemRating).not.toHaveBeenCalled()
  })
})
