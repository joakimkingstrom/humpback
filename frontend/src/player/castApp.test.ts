import { beforeEach, expect, it, vi } from 'vitest'
import type { AppCastEvent } from './native'
import type { Remote } from './engine'

// Casting in the desktop app: its events drive the engine, and the engine's remote drives it.
const engine = vi.hoisted(() => ({
  getPlayerState: () => ({ libraryId: 1 }),
  remoteEnded: vi.fn(),
  remoteState: vi.fn(),
  remoteTime: vi.fn(),
  setRemote: vi.fn<(remote: Remote | null, carryOn?: boolean) => Promise<void>>(async () => undefined),
}))
vi.mock('./engine', () => engine)
vi.mock('../api/client', () => ({
  api: { POST: vi.fn() },
  unwrap: async () => ({ url: 'https://music.example.com/a', cover: null, content_type: type, base: 'https://music.example.com/tv' }),
}))

let type = 'audio/flac'
let tell: (event: AppCastEvent) => void = () => undefined
const app = {
  look: vi.fn(() => () => undefined),
  start: vi.fn(async () => true),
  stop: vi.fn(),
  load: vi.fn(async () => true),
  play: vi.fn(),
  pause: vi.fn(),
  seek: vi.fn(),
  volume: vi.fn(),
  say: vi.fn(),
  onEvent: (f: typeof tell) => {
    tell = f
    return () => undefined
  },
}
vi.mock('./native', () => ({ nativeBridge: () => ({ version: 10, cast: app }) }))
const cast = await import('./cast')
const TARGET = { id: 'tv', name: 'Living room', model: null, screen: true }

beforeEach(async () => {
  vi.clearAllMocks()
  await cast.initCast('31F5A9DE')
})

it('casts with the app, not Google’s library', async () => {
  expect(document.querySelector('script[src*="gstatic"]')).toBeNull()
  expect(await cast.castTo('tv')).toBe(true)
  expect(app.start).toHaveBeenCalledWith('tv', '31F5A9DE')
  tell({ kind: 'casting', target: TARGET })
  tell({ kind: 'casting', target: TARGET })
  expect(engine.setRemote).toHaveBeenCalledTimes(1)
  expect(cast.castTarget()).toBe('tv')
  expect(app.say).toHaveBeenCalledWith('{"type":"hello"}')
  tell({ kind: 'message', text: '{"type":"hello","games":1}' })
  expect(cast.castsGames()).toBe(true)

  const remote = engine.setRemote.mock.calls[0][0]!
  const item = { item_key: 7, title: 'One', artist: null, album: 'Three' } as Parameters<Remote['load']>[0]
  await remote.load(item, 12, true)
  expect(app.load).toHaveBeenCalledWith(
    { url: 'https://music.example.com/a', contentType: 'audio/flac', cover: null, title: 'One', artist: '', album: 'Three', itemKey: 7 },
    12,
    true,
  )
  app.load.mockResolvedValueOnce(false)
  await expect(remote.load(item, 0, true)).rejects.toThrow('couldn’t play')

  tell({ kind: 'playing', state: 'playing', time: 13 })
  expect(engine.remoteTime).toHaveBeenCalledWith(13)
  expect(engine.remoteState).toHaveBeenCalledWith('playing')
  tell({ kind: 'finished' })
  expect(engine.remoteEnded).toHaveBeenCalledTimes(1)

  cast.stopCasting()
  expect(app.stop).toHaveBeenCalled()
  tell({ kind: 'over', why: 'stopped' })
  expect(engine.setRemote).toHaveBeenLastCalledWith(null, true)
  expect(cast.castTarget()).toBeNull()
})

it('plays over AirPlay, with an MP4 of what Apple’s player can’t play', async () => {
  tell({ kind: 'casting', target: { id: 'airplay', name: 'Kitchen', model: 'AirPlay', screen: false } })
  // (No receiver of ours there: nothing's said to it, and karaoke stays here.)
  expect(app.say).not.toHaveBeenCalled()
  const remote = engine.setRemote.mock.calls[0][0]!
  const item = { item_key: 7, title: 'One', artist: null, album: null } as Parameters<Remote['load']>[0]
  await remote.load(item, 0, true)
  expect(app.load).toHaveBeenLastCalledWith(expect.objectContaining({ url: 'https://music.example.com/a' }), 0, true)
  type = 'audio/ogg'
  await remote.load(item, 0, true)
  expect(app.load).toHaveBeenLastCalledWith(
    expect.objectContaining({ url: 'https://music.example.com/tv/7.mp4?l=true', contentType: 'video/mp4' }),
    0,
    true,
  )
  // Told it's an MP3, and it isn't: tried again as an MP4.
  type = 'audio/mpeg'
  app.load.mockResolvedValueOnce(false)
  await remote.load(item, 0, true)
  expect(app.load).toHaveBeenLastCalledWith(expect.objectContaining({ contentType: 'video/mp4' }), 0, true)
  // The speaker's gone: the music waits here.
  tell({ kind: 'over', why: 'ended' })
  expect(engine.setRemote).toHaveBeenLastCalledWith(null, false)
  engine.setRemote.mockClear()
  tell({ kind: 'casting', target: { id: 'airplay', name: 'Kitchen', model: 'AirPlay', screen: false } })
  // Another speaker: the music's there already.
  tell({ kind: 'casting', target: { id: 'airplay', name: 'Bedroom', model: 'AirPlay', screen: false } })
  expect(engine.setRemote).toHaveBeenCalledTimes(1)
})
