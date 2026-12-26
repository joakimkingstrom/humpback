import { QueryClient } from '@tanstack/react-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

/** The player's state, as much as native.ts reads. */
const playerState = (more: Record<string, unknown> = {}) => ({
  libraryId: 1 as number | null,
  status: 'playing',
  position: 30,
  duration: 210,
  items: [] as Record<string, unknown>[],
  index: 0,
  station: null as Record<string, unknown> | null,
  guestDj: null as string | null,
  ...more,
})

const player = vi.hoisted(() => ({
  state: {} as Record<string, unknown>,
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
  canGoBack: vi.fn(() => true),
  canSkip: vi.fn(() => true),
  jumpTo: vi.fn(),
  preferredGuestDj: vi.fn(() => null),
  setGuestDj: vi.fn(async () => undefined),
  tuneStation: vi.fn(async () => undefined),
  next: vi.fn(),
  previous: vi.fn(),
  moar: vi.fn(),
  setItemRating: vi.fn(),
  showNote: vi.fn(),
  handOver: vi.fn(),
}))

const openNowPlaying = vi.hoisted(() => vi.fn())
vi.mock('./nowPlaying', () => ({ openNowPlaying }))

const reloadPlay = vi.hoisted(() => vi.fn(async () => undefined))
vi.mock('../reload', () => ({ reloadPlay }))

const post = vi.hoisted(() => vi.fn())
const get = vi.hoisted(() => vi.fn())
vi.mock('../api/client', async (actual) => ({
  ...(await actual<typeof import('../api/client')>()),
  api: { POST: post, GET: get },
}))

import * as engine from './engine'
import { connectNative, nowPlayingForApp, steadyTime } from './native'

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
  const opened: string[] = []
  let listener: Listener | null = null
  const native = {
    version,
    titleBar: { left: 84, right: 0 },
    colours: (c: unknown) => colours.push(c),
    handles: (what: unknown) => handles.push(what),
    onHistory: () => () => undefined,
    openLink: (link: string) => opened.push(link),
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
    opened,
    send: (command: unknown) => listener?.(command),
    listening: () => listener !== null,
  }
}

const changed = () => player.listeners.forEach((l) => l())

beforeEach(() => {
  player.state = playerState()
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
      time: { position: 30, duration: 210, at: expect.any(Number) },
      dj: { on: null, last: null, station: false },
      can: { previous: true, next: true },
      upNext: [],
    })
    expect(nowPlayingForApp({ scale: 'thumbs', like: 8 })).toMatchObject({ scale: 'thumbs', like: 8 })
    player.item = null
    expect(nowPlayingForApp()).toBeNull()
  })

  it('tells it what’s next, the DJ, and what the buttons can do (bridge 7)', () => {
    const track = (id: number, title: string) => ({ ...ITEM, item_id: id, title })
    player.state = playerState({
      items: [
        track(6, 'Before'),
        track(7, 'Still into You'),
        track(8, 'Pool'),
        track(9, 'Ain’t It Fun'),
        track(10, 'Fake Happy'),
        track(11, 'Hard Times'),
      ],
      index: 1,
      guestDj: 'stretch',
    })
    vi.mocked(engine.canSkip).mockReturnValueOnce(false)
    expect(nowPlayingForApp()).toMatchObject({
      dj: { on: 'stretch', last: 'stretch', station: false },
      can: { previous: true, next: false },
      upNext: [
        { id: 8, title: 'Pool', artist: 'Paramore', cover: expect.stringContaining('size=64') },
        { id: 9, title: 'Ain’t It Fun', artist: 'Paramore', cover: expect.stringMatching(/^http/) },
        { id: 10, title: 'Fake Happy', artist: 'Paramore', cover: expect.any(String) },
      ],
    })
    // (Off, it remembers the last one; a station's "none" is off.)
    player.state = playerState({ station: { spec: { dj: 'none' } } })
    expect(nowPlayingForApp()?.dj).toEqual({ on: null, last: 'stretch', station: true })
    player.state = playerState({ station: { spec: { dj: 'bridge' } } })
    expect(nowPlayingForApp()?.dj).toEqual({ on: 'bridge', last: 'bridge', station: true })
  })

  it('tells it of the time only when it jumps, not as it runs', () => {
    const told = nowPlayingForApp()!
    const later = { ...told, time: { ...told.time, position: 40, at: told.time.at + 10_000 } }
    expect(steadyTime(later, told)).toEqual(told)
    const sought = { ...told, time: { ...told.time, position: 120, at: told.time.at + 10_000 } }
    expect(steadyTime(sought, told)?.time.position).toBe(120)
    const paused = { ...told, playing: false, time: { ...told.time, position: 40, at: told.time.at + 10_000 } }
    expect(steadyTime(paused, told)).toBe(paused)
    // (Paused, the time stands still.)
    expect(steadyTime({ ...paused, time: { ...paused.time, at: paused.time.at + 5_000 } }, paused)).toEqual(paused)
  })

  it('turns the DJ off and on, and plays a track from what’s next', async () => {
    const app = fakeBridge(7)
    const stop = connectNative(new QueryClient())
    app.send({ kind: 'dj', dj: null })
    app.send({ kind: 'dj', dj: 'freeze' })
    app.send({ kind: 'dj', dj: 'arc' })
    app.send({ kind: 'dj', dj: 'someone new' })
    await vi.waitFor(() => expect(engine.setGuestDj).toHaveBeenCalledTimes(2))
    expect(vi.mocked(engine.setGuestDj).mock.calls).toEqual([[null], ['freeze']])
    player.state = playerState({ station: { spec: { dj: 'bridge' } } })
    app.send({ kind: 'dj', dj: null })
    app.send({ kind: 'dj', dj: 'arc' })
    app.send({ kind: 'dj', dj: 'someone new' })
    await vi.waitFor(() => expect(engine.tuneStation).toHaveBeenCalledTimes(2))
    expect(vi.mocked(engine.tuneStation).mock.calls).toEqual([[{ dj: 'none' }], [{ dj: 'arc' }]])
    app.send({ kind: 'play-item', id: 9 })
    expect(engine.jumpTo).toHaveBeenCalledWith(9)
    app.send({ kind: 'now-playing' })
    expect(openNowPlaying).toHaveBeenCalledOnce()
    stop()
  })

  it('tells it of changes only', () => {
    const app = fakeBridge()
    const stop = connectNative(new QueryClient())
    expect(app.told).toHaveLength(1)
    changed()
    changed()
    expect(app.told).toHaveLength(1)
    player.state = playerState({ status: 'paused' })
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

  describe('a public link opened in the app (bridge 8)', () => {
    const shared = { kind: 'shared', link: 'https://music.example.com/s/abcDEF123456', token: 'abcDEF123456' }
    const answer = (data: unknown) => ({ data, response: new Response(null, { status: 200 }) })

    it('opens the album or the soniverse here, when it’s in the library', async () => {
      const app = fakeBridge(8)
      const goTo = vi.fn()
      const stop = connectNative(new QueryClient(), goTo)
      expect(app.handles).toEqual([['reload', 'titlebar', 'undo-rating', 'shared']])
      get.mockResolvedValueOnce(answer({ library_id: 1, kind: 'song', item_key: 70, album_item_key: 7 }))
      app.send(shared)
      await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith('/library/albums/7'))
      expect(get).toHaveBeenCalledWith('/api/shares/here/{token}', { params: { path: { token: shared.token } } })
      get.mockResolvedValueOnce(answer({ library_id: 1, kind: 'soniverse', item_key: null, album_item_key: null }))
      app.send(shared)
      await vi.waitFor(() => expect(goTo).toHaveBeenCalledWith('/library/soniverse'))
      expect(app.opened).toEqual([])
      stop()
    })

    it('has the app show the link’s own page, when it’s someone else’s', async () => {
      const app = fakeBridge(8)
      const goTo = vi.fn()
      const stop = connectNative(new QueryClient(), goTo)
      get.mockResolvedValueOnce({ error: { detail: 'Not found' }, response: new Response(null, { status: 404 }) })
      app.send(shared)
      await vi.waitFor(() => expect(app.opened).toEqual([shared.link]))
      expect(goTo).not.toHaveBeenCalled()
      stop()
    })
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
