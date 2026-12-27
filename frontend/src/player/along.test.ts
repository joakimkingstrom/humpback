import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { OnAir, OnAirTrack } from '../api/broadcasts'
import { Along, followBroadcast, givesWay, whatNow, type Said } from './along'

const track = (id: number, more: Partial<OnAirTrack> = {}): OnAirTrack => ({
  id,
  title: `Track ${id}`,
  artist: 'Someone',
  album: null,
  year: null,
  duration_ms: 200_000,
  requested: false,
  playable: true,
  ...more,
})
const on = (id: number, seconds: number, more: Partial<OnAir> = {}): OnAir => ({
  state: 'playing',
  by: 'robin',
  listeners: 1,
  track: track(id),
  position_ms: seconds * 1000,
  next_id: id + 1,
  coming: null,
  quality: 'original',
  can: 'listen',
  requests_open: false,
  ...more,
})

describe('what to do', () => {
  const doing = (item: number, at: number, ended = false) => ({ item, at, length: 200, ended })

  it('leaves a listener a little out alone, and moves one further out', () => {
    expect(whatNow(on(1, 0), 50, doing(1, 48))).toBe('stay')
    expect(whatNow(on(1, 0), 50, doing(1, 40))).toBe('move')
  })

  it('lets a track end, and the next begin, a moment apart from the broadcaster', () => {
    expect(whatNow(on(2, 0), 1, doing(1, 198.5))).toBe('stay')
    expect(whatNow(on(1, 0), 199, doing(2, 1))).toBe('stay')
    expect(whatNow(on(1, 0), 200, doing(1, 200, true))).toBe('stay')
  })

  it('follows a skip at once, and back again', () => {
    expect(whatNow(on(2, 0), 0, doing(1, 90))).toBe('change')
    expect(whatNow(on(1, 0), 20, doing(2, 1))).toBe('change')
    expect(whatNow(on(1, 0), 5, doing(1, 200, true))).toBe('move')
  })

  it('is quiet when nothing can be heard', () => {
    expect(whatNow(on(1, 0, { state: 'paused' }), 10, doing(1, 10))).toBe('quiet')
    expect(whatNow(on(1, 0, { track: track(1, { playable: false }) }), 10, null)).toBe('quiet')
    expect(whatNow(null, 0, null)).toBe('quiet')
  })
})

describe('how a track gives way to the next', () => {
  it('plays out near its end, fades when skipped, and cuts where the volume can’t be set', () => {
    expect(givesWay(8, true)).toEqual({ out: 8, in: 1.2 })
    expect(givesWay(8, false)).toEqual({ out: 8, in: 1.2 })
    expect(givesWay(90, true)).toEqual({ out: 1.2, in: 1.2 })
    expect(givesWay(90, false)).toBeNull()
    expect(givesWay(0, true)).toBeNull()
    expect(givesWay(NaN, true)).toBeNull()
  })
})

/** An audio element, as far as this needs one. */
class Sound extends EventTarget {
  src = ''
  preload = ''
  volume = 1
  muted = false
  paused = true
  ended = false
  currentTime = 0
  duration = 200
  readyState = 0
  play() {
    this.paused = false
    return Promise.resolve()
  }
  pause() {
    this.paused = true
  }
  load() {
    this.readyState = 0
    this.currentTime = 0
  }
  removeAttribute() {
    this.src = ''
  }
  /** The browser's loaded enough to know its length. */
  loaded() {
    this.readyState = 1
    this.dispatchEvent(new Event('loadedmetadata'))
  }
  finish() {
    this.currentTime = this.duration
    this.ended = true
    this.paused = true
    this.dispatchEvent(new Event('ended'))
  }
}

describe('the player', () => {
  let sounds: Sound[]
  let along: Along
  beforeEach(() => {
    vi.useFakeTimers()
    sounds = []
    along = new Along(
      'tok',
      () => undefined,
      () => {
        const s = new Sound()
        sounds.push(s)
        return s as unknown as HTMLAudioElement
      },
    )
  })
  afterEach(() => {
    along.stop()
    vi.useRealTimers()
  })
  const playing = () => sounds.find((s) => s.src.includes('/tracks/') && !s.paused)

  it('plays nothing until asked, then from where the broadcaster is', () => {
    along.hello('me')
    along.hear(on(1, 30))
    expect(sounds.every((s) => !s.src)).toBe(true)
    vi.advanceTimersByTime(10_000)
    expect(along.position()).toBe(40)
    along.listen()
    const s = playing()!
    expect(s.src).toBe('/api/broadcast/tok/tracks/1/stream?listener=me&quality=original')
    s.loaded()
    expect(s.currentTime).toBe(40)
  })

  it('loads the next track ahead, and goes on to it at once', () => {
    along.hello('me')
    along.hear(on(1, 150))
    along.listen()
    const first = playing()!
    first.loaded()
    first.currentTime = 156
    vi.advanceTimersByTime(5_000)
    const second = sounds.find((s) => s !== first)!
    expect(second.src).toContain('/tracks/2/')
    vi.advanceTimersByTime(43_000)
    first.finish()
    expect(playing()).toBe(second)
    second.loaded()
    expect(second.currentTime).toBe(0)
    // The broadcaster gets there a second later: it plays on.
    along.hear(on(2, 0))
    expect(playing()).toBe(second)
  })

  it('lets the end of a track play out under the next, going down', () => {
    along.hello('me')
    along.hear(on(1, 180))
    along.listen()
    along.setVolume(0.5)
    const first = playing()!
    first.loaded()
    first.currentTime = 190
    along.hear(on(2, 4))
    const second = sounds.find((s) => s !== first)!
    second.loaded()
    expect([first.paused, second.paused]).toEqual([false, false])
    vi.advanceTimersByTime(5_000)
    expect(first.volume).toBeCloseTo(0.5 * Math.SQRT1_2, 2)
    expect(second.volume).toBe(0.5)
    // (What's shown is the new one, and the next isn't loaded over the one going out.)
    expect(along.position()).toBe(second.currentTime)
    vi.advanceTimersByTime(5_100)
    expect([first.paused, first.src, second.paused]).toEqual([true, '', false])
  })

  it('stops both at once when the broadcaster pauses in a fade', () => {
    along.hello('me')
    along.hear(on(1, 180))
    along.listen()
    const first = playing()!
    first.loaded()
    first.currentTime = 190
    along.hear(on(2, 4))
    along.hear(on(2, 5, { state: 'paused' }))
    expect(sounds.every((s) => s.paused)).toBe(true)
    expect(sounds.every((s) => s.volume === 1)).toBe(true)
  })

  it('pauses and carries on with the broadcaster', () => {
    along.hello('me')
    along.hear(on(1, 30))
    along.listen()
    const s = playing()!
    s.loaded()
    along.hear(on(1, 31, { state: 'paused' }))
    expect(s.paused).toBe(true)
    along.hear(on(1, 31))
    expect(s.paused).toBe(false)
  })

  it('asks for the track converted when the browser can’t play it, and says so when that fails too', () => {
    along.hello('me')
    along.hear(on(1, 30))
    along.listen()
    const s = playing()!
    s.dispatchEvent(new Event('error'))
    expect(s.src).toContain('&convert=true')
    expect(along.problem).toBe(false)
    s.dispatchEvent(new Event('error'))
    expect(along.problem).toBe(true)
    along.hear(on(2, 0))
    expect(along.problem).toBe(false)
  })

  it('asks again as who it is now, when the line opened again meanwhile', () => {
    along.hello('before')
    along.hear(on(1, 30))
    along.listen()
    const s = playing()!
    along.hello('after')
    s.dispatchEvent(new Event('error'))
    expect(s.src).toBe('/api/broadcast/tok/tracks/1/stream?listener=after&quality=original')
  })

  it('loads the track again when the quality it was in has changed', () => {
    along.hello('me')
    along.hear(on(1, 30))
    along.listen()
    const s = playing()!
    s.loaded()
    along.hear(on(1, 31, { quality: '128' }))
    // (What's loaded plays on; it's only once the rest is refused that it's asked for again.)
    expect(s.src).toContain('quality=original')
    s.readyState = 0
    s.dispatchEvent(new Event('error'))
    expect(s.src).toContain('quality=128')
    s.loaded()
    expect(s.currentTime).toBe(31)
  })
})

describe('the line', () => {
  afterEach(() => vi.unstubAllGlobals())
  const answer = (text: string) => new Response(text, { headers: { 'content-type': 'text/event-stream' } })

  it('opens again as who it was, and ends when the broadcast does', async () => {
    vi.useFakeTimers()
    const asked: (string | null)[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => {
        asked.push(new URL(url, 'http://x').searchParams.get('back'))
        return asked.length === 1
          ? answer(`retry: 3000\n\nevent: hello\ndata: {"listener":"me"}\n\nevent: now\ndata: ${JSON.stringify(on(1, 5))}\n\n`)
          : answer('event: over\ndata: {}\n\n')
      }),
    )
    const said: Said[] = []
    const done = followBroadcast('tok', (s) => said.push(s), new AbortController().signal)
    await vi.advanceTimersByTimeAsync(10_000)
    await done
    expect(asked).toEqual([null, 'me'])
    expect(said.map((s) => s.kind)).toEqual(['hello', 'now', 'over'])
    vi.useRealTimers()
  })

  it('is over when the link does nothing any more', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response('{}', { status: 404 })),
    )
    const said: Said[] = []
    await followBroadcast('tok', (s) => said.push(s), new AbortController().signal)
    expect(said).toEqual([{ kind: 'over' }])
  })
})
