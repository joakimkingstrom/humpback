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
    // (As long as the broadcaster's own.)
    expect(givesWay(90, true, { out: 3, in: 2 })).toEqual({ out: 3, in: 2 })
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

  const plan = (at: number, more: Partial<NonNullable<OnAir['handover']>> = {}) => ({
    item_id: 2,
    at_ms: at * 1000,
    from_ms: 0,
    out_after_ms: null,
    out_ms: 0,
    in_after_ms: 0,
    in_ms: 0,
    ...more,
  })
  /** Listening to the first track, `at` seconds in; `next`: the player the second one goes on. */
  const at = (seconds: number, more: Partial<OnAir>) => {
    along.hello('me')
    along.hear(on(1, seconds, more))
    along.listen()
    const first = playing()!
    first.loaded()
    vi.advanceTimersByTime(5_000)
    const next = sounds.find((s) => s !== first)!
    next.loaded()
    const goesOn = (to: number) => {
      first.currentTime = to
      first.dispatchEvent(new Event('timeupdate'))
    }
    return { first, next, goesOn }
  }

  it('starts the next track where the broadcaster’s player said, both at full volume', () => {
    const { first, next, goesOn } = at(180, { handover: plan(192) })
    goesOn(191)
    expect(next.src).toContain('/tracks/2/')
    expect(next.paused).toBe(true)
    // (To the moment, not to the next time update.)
    goesOn(191.7)
    vi.advanceTimersByTime(200)
    expect(next.paused).toBe(true)
    first.currentTime = 192
    vi.advanceTimersByTime(110)
    expect([first.paused, next.paused, first.volume, next.volume]).toEqual([false, false, 1, 1])
    // The broadcaster's still shows the one before for a while, then the next: neither moves it.
    along.hear(on(1, 193, { handover: plan(192) }))
    vi.advanceTimersByTime(2_000)
    next.currentTime = 2
    along.hear(on(2, 3))
    expect([first.paused, next.paused, next.currentTime]).toEqual([false, false, 2])
    vi.advanceTimersByTime(3_000)
    expect([first.volume, next.volume]).toEqual([1, 1])
    first.finish()
    expect([first.src, next.paused]).toEqual(['', false])
  })

  it('fades a long ending as the broadcaster’s does, from where it does', () => {
    const { first, next, goesOn } = at(130, { handover: plan(140, { out_after_ms: 2_000, out_ms: 10_000 }) })
    // (Loaded in time for it, though the track itself has a minute left.)
    expect(next.src).toContain('/tracks/2/')
    goesOn(140)
    vi.advanceTimersByTime(1_900)
    expect(first.volume).toBe(1)
    vi.advanceTimersByTime(5_100)
    expect(first.volume).toBeCloseTo(Math.SQRT1_2, 1)
    expect(next.volume).toBe(1)
    vi.advanceTimersByTime(5_100)
    expect([first.paused, next.paused]).toEqual([true, false])
  })

  it('keeps the next track silent until it takes over, and starts it past talk', () => {
    const { first, next, goesOn } = at(180, {
      handover: plan(190, { from_ms: 1_000, out_after_ms: 3_000, out_ms: 1_000, in_after_ms: 3_000, in_ms: 300 }),
    })
    goesOn(190)
    expect(next.currentTime).toBe(1)
    vi.advanceTimersByTime(2_900)
    expect([first.volume, next.volume]).toEqual([1, 0])
    vi.advanceTimersByTime(500)
    expect(next.volume).toBe(1)
    vi.advanceTimersByTime(700)
    expect([first.paused, next.paused]).toEqual([true, false])
  })

  it('catches up with a fade the broadcaster is already in, and ignores a plan when they skip', () => {
    const { first, next } = at(180, { handover: plan(192, { out_after_ms: 0, out_ms: 4_000 }) })
    // (A moment behind: it's told the next is on before it got there.)
    first.currentTime = 194
    along.hear(on(2, 2))
    expect([first.paused, next.paused]).toEqual([false, false])
    expect(first.volume).toBeCloseTo(Math.SQRT1_2, 1)
    // Then a skip to the next, fading as long as theirs did.
    vi.advanceTimersByTime(5_000)
    along.hear(on(2, 7, { handover: { ...plan(190), item_id: 3 } }))
    next.currentTime = 60
    along.hear(on(3, 0, { skipped: { out_ms: 3_000, in_ms: 1_000 } }))
    vi.advanceTimersByTime(1_500)
    expect(next.volume).toBeCloseTo(Math.SQRT1_2, 1)
    vi.advanceTimersByTime(1_600)
    expect(next.paused).toBe(true)
  })

  it('keeps the plan of the track it’s still in when the next one comes with its own', () => {
    const { first, next } = at(180, { handover: plan(192, { out_after_ms: 0, out_ms: 4_000 }) })
    first.currentTime = 194
    along.hear(on(2, 2, { handover: { ...plan(190), item_id: 3 } }))
    expect([first.paused, next.paused]).toEqual([false, false])
    // (As planned, two seconds into four: not the fade of a track that gave no plan.)
    expect(first.volume).toBeCloseTo(Math.SQRT1_2, 1)
    vi.advanceTimersByTime(2_100)
    expect(first.paused).toBe(true)
  })

  it('goes back when the broadcaster moves back before the next track’s start', () => {
    const { first, next, goesOn } = at(180, { handover: plan(192) })
    goesOn(192)
    expect(next.paused).toBe(false)
    along.hear(on(1, 60, { handover: plan(192) }))
    first.loaded()
    expect([first.src.includes('/tracks/1/'), first.paused, first.currentTime]).toEqual([true, false, 60])
    // (And doesn't skip on from there: the plan's for later.)
    vi.advanceTimersByTime(3_000)
    expect([first.paused, next.paused]).toEqual([false, true])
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
