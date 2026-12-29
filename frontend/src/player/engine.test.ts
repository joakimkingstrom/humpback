import { afterEach, beforeEach, expect, it, vi } from 'vitest'

/**
 * The engine against a fake server (fetch) and fake audio elements (jsdom has no playback):
 * playing makes them fire `playing`, pausing fires `pause`, and a test ends a song with
 * `ended`.
 */

type Item = {
  item_id: number
  item_key: number
  title: string
  codec: string
  duration_ms: number
  bit_depth?: number
  sampling_rate?: number
  gain?: number
  peak?: number
  album_item_key?: number
  music_from?: number
  music_until?: number
}

const songs = (keys: number[], first = 500): Item[] =>
  keys.map((k, i) => ({ item_id: first + i, item_key: k, title: `Song ${k}`, codec: 'flac', duration_ms: 200_000 }))

function queue(items: Item[], selected = items[0].item_id) {
  return {
    queue_id: 77,
    version: 1,
    selected_item_id: selected,
    total: items.length,
    shuffled: false,
    items: items.map((x) => ({
      artist: 'Radiohead',
      album: 'OK Computer',
      album_item_key: 200,
      artist_item_key: 100,
      thumb: null,
      container: 'flac',
      bitrate: 900,
      sampling_rate: 44100,
      bit_depth: 16,
      loudness: -9,
      gain: -3,
      peak: 1,
      start_ramp: [],
      end_ramp: [],
      ...x,
    })),
  }
}

let served: ReturnType<typeof queue> & { station?: unknown; dj?: string | null; close?: unknown[] }
/** Answers for other paths (by the path’s end), instead of the queue (a function: what it
 * returns, as the request comes). */
const answers = new Map<string, unknown>()
/** Paths (by their end) the server says no to, with the status. */
const refusals = new Map<string, number>()
/** The queue's version the server's timeline answer says (it changes it as a track starts). */
let timelineVersion: number | null = 1
const requests: { method: string; path: string; search: string; body: unknown; player: string | null }[] = []

const fetchMock = vi.fn(async (input: Request) => {
  const url = new URL(input.url)
  const body =
    input.method === 'GET'
      ? null
      : await input
          .clone()
          .json()
          .catch(() => null)
  requests.push({ method: input.method, path: url.pathname, search: url.search, body, player: input.headers.get('x-humpback-player') })
  if (url.pathname.endsWith('/timeline'))
    return new Response(JSON.stringify({ queue_version: timelineVersion }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })
  for (const [end, status] of refusals)
    if (url.pathname.endsWith(end))
      return new Response(JSON.stringify({ detail: 'No' }), { status, headers: { 'content-type': 'application/json' } })
  for (const [end, answer] of answers)
    if (url.pathname.endsWith(end))
      return new Response(JSON.stringify(typeof answer === 'function' ? answer() : answer), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      })
  return new Response(JSON.stringify(served), { status: 200, headers: { 'content-type': 'application/json' } })
})

const media = new WeakMap<HTMLMediaElement, { paused: boolean; time: number }>()
const m = (el: HTMLMediaElement) => {
  if (!media.has(el)) media.set(el, { paused: true, time: 0 })
  return media.get(el)!
}

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  requests.length = 0
  answers.clear()
  refusals.clear()
  timelineVersion = 1
  vi.stubGlobal('fetch', fetchMock)
  const proto = HTMLMediaElement.prototype
  Object.defineProperty(proto, 'paused', {
    configurable: true,
    get() {
      return m(this).paused
    },
  })
  Object.defineProperty(proto, 'currentTime', {
    configurable: true,
    get() {
      return m(this).time
    },
    set(v: number) {
      m(this).time = v
    },
  })
  Object.defineProperty(proto, 'readyState', { configurable: true, get: () => 4 })
  proto.play = vi.fn(function (this: HTMLMediaElement) {
    m(this).paused = false
    this.dispatchEvent(new Event('playing'))
    return Promise.resolve()
  })
  proto.pause = vi.fn(function (this: HTMLMediaElement) {
    if (m(this).paused) return
    m(this).paused = true
    this.dispatchEvent(new Event('pause'))
  })
  proto.canPlayType = vi.fn((type: string) => (type.includes('alac') ? '' : 'probably')) as never
})

afterEach(() => vi.unstubAllGlobals())

const flush = () => new Promise((r) => setTimeout(r, 0))

async function engine() {
  return import('./engine')
}

/** The audio element that’s playing (the one whose song is the current one). */
function playingSrc(e: Awaited<ReturnType<typeof engine>>) {
  return e.getPlayerState().items[e.getPlayerState().index]?.item_key
}

it('plays an album, hands over to the next song, and tells Plex', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  const create = requests.find((r) => r.method === 'POST' && r.path.endsWith('/player/queues'))!
  expect(create.body).toEqual({ kind: 'album', key: 200, shuffle: false })
  expect(create.player).toMatch(/^[A-Za-z0-9-]{8,64}$/)
  expect(e.getPlayerState()).toMatchObject({ status: 'playing', index: 0, label: 'OK Computer', libraryId: 5 })
  const audio = document.querySelectorAll('audio') // (not in the page: the engine keeps its own)
  expect(audio).toHaveLength(0)
  expect(requests.some((r) => r.path.endsWith('/timeline') && (r.body as { state: string }).state === 'playing')).toBe(true)

  // The song ends: the next one plays, and Plex hears the first one stopped at its end.
  const el = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  expect(el.src).toContain('/api/libraries/5/player/tracks/300/stream?player=')
  el.dispatchEvent(new Event('ended'))
  await flush()
  expect(playingSrc(e)).toBe(301)
  const stopped = requests.filter((r) => r.path.endsWith('/timeline') && (r.body as { state: string }).state === 'stopped')
  expect(stopped[0].body).toMatchObject({ item_key: 300, time_ms: 200_000, queue_id: 77, item_id: 500 })
})

it('goes back a song early on, and to the start of the song later', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'songs', item_keys: [300, 301, 302] })
  e.next()
  await flush()
  expect(playingSrc(e)).toBe(301)
  e.seek(30)
  e.previous()
  expect(e.getPlayerState().position).toBe(0)
  expect(playingSrc(e)).toBe(301)
  e.previous()
  await flush()
  expect(playingSrc(e)).toBe(300)
})

it('a slow answer about the queue doesn’t change which track is shown as playing', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  // A slow network: what's around the next track comes only after Back's been pressed (and
  // after what's around the track before).
  let release!: () => void
  const gate = new Promise<void>((r) => (release = r))
  let first = true
  vi.stubGlobal('fetch', async (input: Request) => {
    if (input.method === 'GET' && new URL(input.url).pathname.endsWith('/player/queues/77') && first) {
      first = false
      await gate
    }
    return fetchMock(input)
  })
  e.next()
  await flush()
  expect(playingSrc(e)).toBe(301)
  e.previous()
  await flush()
  expect(playingSrc(e)).toBe(300)
  release()
  await flush()
  await flush()
  // Still the track that plays.
  expect(playingSrc(e)).toBe(300)
  const el = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  expect(el.src).toContain('/tracks/300/stream')
})

it('after a long pause, resuming asks for the track again, from where it was', async () => {
  served = queue(songs([300, 301]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  await flush()
  const el = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  const src = vi.spyOn(HTMLMediaElement.prototype, 'src', 'set')
  vi.useFakeTimers({ toFake: ['Date'] })
  try {
    el.currentTime = 42
    e.pause()
    expect(e.getPlayerState().status).toBe('paused')
    // A short pause: on as it was.
    vi.advanceTimersByTime(20_000)
    e.resume()
    expect(src).not.toHaveBeenCalled()
    expect(e.getPlayerState().status).toBe('playing')
    // A night's: the track's asked for again, and it goes on from where it was.
    e.pause()
    vi.advanceTimersByTime(10 * 60 * 60 * 1000)
    e.resume()
    expect(src).toHaveBeenCalledTimes(1)
    expect(String(src.mock.calls[0][0])).toContain('/tracks/300/stream')
    el.currentTime = 0
    el.dispatchEvent(new Event('loadedmetadata'))
    expect(el.currentTime).toBe(42)
    expect(e.getPlayerState().status).toBe('playing')
  } finally {
    vi.useRealTimers()
    src.mockRestore()
  }
})

it('playing but not moving on: the track is asked for again', async () => {
  served = queue(songs([300, 301]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  await flush()
  const el = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  const src = vi.spyOn(HTMLMediaElement.prototype, 'src', 'set')
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  try {
    // Waiting for more, and it comes: nothing's done.
    el.currentTime = 10
    el.dispatchEvent(new Event('waiting'))
    el.currentTime = 12
    vi.advanceTimersByTime(20_000)
    expect(src).not.toHaveBeenCalled()
    // Waiting, and nothing comes: asked for again, and played.
    el.dispatchEvent(new Event('waiting'))
    vi.advanceTimersByTime(20_000)
    expect(src).toHaveBeenCalledTimes(1)
    expect(el.paused).toBe(false)
    // Not while paused.
    e.pause()
    el.dispatchEvent(new Event('stalled'))
    vi.advanceTimersByTime(20_000)
    expect(src).toHaveBeenCalledTimes(1)
  } finally {
    vi.useRealTimers()
    src.mockRestore()
  }
})

it('repeats a song, and stops at the end of the queue (autoplay off)', async () => {
  served = queue(songs([300, 301]))
  const e = await engine()
  e.setPlayerOptions({ autoplay: false, albums: 'next' })
  await e.start(5, { kind: 'album', key: 200 })
  e.cycleRepeat()
  e.cycleRepeat()
  expect(e.getPlayerState().repeat).toBe('one')
  const el = () => (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  el().dispatchEvent(new Event('ended'))
  await flush()
  expect(playingSrc(e)).toBe(300)
  e.cycleRepeat() // off
  e.next()
  await flush()
  el().dispatchEvent(new Event('ended'))
  await flush()
  await flush()
  expect(e.getPlayerState()).toMatchObject({ status: 'paused', index: 1 })
})

it('converts a track the browser can’t play, and follows the quality chosen', async () => {
  served = queue([
    ...songs([300]),
    { item_id: 600, item_key: 301, title: 'Lossless', codec: 'alac', duration_ms: 1000 },
    { item_id: 601, item_key: 302, title: 'Hi-res', codec: 'flac', bit_depth: 24, sampling_rate: 96000, duration_ms: 1000 },
  ])
  const e = await engine()
  const { setQuality } = await import('./quality')
  await e.start(5, { kind: 'album', key: 200 })
  const playingEl = () => (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  expect(playingEl().src).not.toContain('&t=') // (a FLAC this browser plays: as it is)
  e.next()
  await flush()
  // ALAC isn’t skipped any more: it’s converted to FLAC, lossless.
  expect(playingSrc(e)).toBe(301)
  expect(e.getPlayerState().error).toBeNull()
  expect(playingEl().src).toContain('/tracks/301/stream?player=')
  expect(playingEl().src).toContain('&t=flac')
  // CD quality: the hi-res FLAC comes down to 16-bit at 48 kHz’s family (96 kHz: 48).
  setQuality({ home: 'cd', mobile: 'cd' })
  e.next()
  await flush()
  expect(playingSrc(e)).toBe(302)
  expect(playingEl().src).toContain('&t=cd48')
  setQuality({ home: 'original', mobile: 'original' })
})

it('stops and closes, and comes back paused after a reload', async () => {
  served = queue(songs([300, 301, 302]))
  let e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  e.next()
  await flush()
  e.seek(42)
  e.pause()
  const kept = JSON.parse(localStorage.getItem('humpback-player')!)
  expect(kept).toMatchObject({ libraryId: 5, queueId: 77, itemId: 501, position: 42, label: 'OK Computer' })

  // A reload: the same queue, at the same song and place, paused.
  vi.resetModules()
  served = queue(songs([300, 301, 302]), 501)
  e = await engine()
  await e.restore()
  expect(e.getPlayerState()).toMatchObject({ status: 'paused', index: 1, position: 42, queueId: 77 })

  e.stop()
  expect(e.getPlayerState()).toMatchObject({ status: 'idle', items: [], libraryId: null })
  expect(JSON.parse(localStorage.getItem('humpback-player')!).queueId).toBeUndefined()
})

it('carries on playing through a reload it was handed over for', async () => {
  served = queue(songs([300, 301, 302]))
  let e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  e.next()
  await flush()
  e.seek(97)
  e.handOver()
  expect(JSON.parse(localStorage.getItem('humpback-player')!)).toMatchObject({ itemId: 501, position: 97 })

  // The page loads again: the same song, from the same place, playing.
  vi.resetModules()
  served = queue(songs([300, 301, 302]), 501)
  e = await engine()
  await e.restore()
  await flush()
  expect(e.getPlayerState()).toMatchObject({ status: 'playing', index: 1, queueId: 77 })
  expect(playingSrc(e)).toBe(301)
  expect(e.getPlayerState().position).toBeGreaterThanOrEqual(97)
  // (Once: a reload after that comes back paused, as usual.)
  expect(sessionStorage.getItem('humpback-carry-on')).toBeNull()
  e.stop()
})

it('comes back paused when it was paused, or the hand-over is old', async () => {
  served = queue(songs([300, 301, 302]))
  let e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  e.pause()
  e.handOver()
  vi.resetModules()
  served = queue(songs([300, 301, 302]))
  e = await engine()
  await e.restore()
  expect(e.getPlayerState().status).toBe('paused')

  sessionStorage.setItem('humpback-carry-on', JSON.stringify({ at: Date.now() - 60_000, playing: true }))
  vi.resetModules()
  e = await engine()
  await e.restore()
  expect(e.getPlayerState().status).toBe('paused')
  e.stop()
})

it('tries a song again once before skipping it', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  const el = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  el.dispatchEvent(new Event('error')) // a moment’s failure: the same song again
  await flush()
  expect(playingSrc(e)).toBe(300)
  expect(e.getPlayerState().error).toBeNull()
  el.dispatchEvent(new Event('error')) // and again: skipped
  await flush()
  expect(playingSrc(e)).toBe(301)
  expect(e.getPlayerState().error).toContain('Song 300 couldn’t be played')
})

it('stops after a few songs fail in a row, instead of racing through the queue', async () => {
  served = queue(songs([300, 301, 302, 303, 304, 305]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  HTMLMediaElement.prototype.play = vi.fn(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event('error'))
    return Promise.resolve()
  })
  // The next song fails, and the two after it: it stops there, and says why.
  e.next()
  for (let i = 0; i < 6; i++) await flush()
  const s = e.getPlayerState()
  expect(s.status).toBe('paused')
  expect(s.index).toBeLessThanOrEqual(3)
  expect(s.error).toContain('may be down')
})

/** The two decks' elements (made by the engine), the playing one first. */
function elements() {
  return [...new Set((HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts as HTMLMediaElement[])]
}

/** Ramps for 300 (quiet for its last 4.2 s) and 301 (quiet for its first 1.8 s), at −12 dB: measured. */
function rampsServed() {
  const none = { levels: [], start_ramp: [], end_ramp: [] }
  answers.set('/300/levels', {
    ...none,
    end_ramp: [
      [-40, 0],
      [-20, 3],
      [0, 6],
    ],
  })
  answers.set('/301/levels', {
    ...none,
    start_ramp: [
      [-40, 0],
      [-9, 2],
      [0, 4],
    ],
  })
}

it('starts the next track in the quiet ending, both at full volume, and shows it once louder', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  // Two tracks from different albums (an album’s are played gapless).
  served = queue(songs([300, 301]).map((s, i) => ({ ...s, album_item_key: 200 + i })) as Item[])
  rampsServed()
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: true, quietEnd: -12, quietStart: -12 })
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  await flush()
  // (Both measured as soon as they’re queued: long before the fade.)
  expect(requests.filter((r) => r.path.endsWith('/levels')).map((r) => r.path.split('/').at(-2))).toEqual(['300', '301'])
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
  try {
    const first = elements()[0]
    first.currentTime = 193.5
    first.dispatchEvent(new Event('timeupdate')) // (7 s left: not yet)
    await flush()
    expect(elements().filter((x) => !x.paused)).toEqual([first])
    first.currentTime = 194.5
    first.dispatchEvent(new Event('timeupdate')) // (5.5 s left: its quiet ending and the next’s intro)
    await flush()
    const second = elements().find((x) => x !== first)!
    expect(second.paused).toBe(false)
    expect(first.paused).toBe(false)
    // Neither’s volume changes.
    expect(first.volume).toBeCloseTo(0.8)
    expect(second.volume).toBeCloseTo(0.8)
    // The outgoing track’s shown until its ending is quieter than the next’s intro (1.8 s in).
    vi.advanceTimersByTime(1700)
    first.dispatchEvent(new Event('timeupdate'))
    expect(playingSrc(e)).toBe(300)
    vi.advanceTimersByTime(300)
    first.dispatchEvent(new Event('timeupdate'))
    expect(playingSrc(e)).toBe(301)
    expect(first.volume).toBeCloseTo(0.8)
    // It plays out to its end, and is let go then.
    first.dispatchEvent(new Event('ended'))
    await flush()
    expect(first.paused).toBe(true)
    expect(first.getAttribute('src')).toBeNull()
    expect(playingSrc(e)).toBe(301)
    expect(e.getPlayerState().index).toBe(1)
  } finally {
    vi.useRealTimers()
    delete (HTMLMediaElement.prototype as { duration?: number }).duration
  }
})

it('says ahead how the next track will start, for those listening along', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  served = queue(songs([300, 301, 302]).map((s, i) => ({ ...s, album_item_key: 200 + i })) as Item[])
  rampsServed()
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: true, skipSeconds: 3, quietEnd: -12, quietStart: -12 })
  await e.start(5, { kind: 'songs', item_keys: [300, 301, 302] })
  await flush()
  const said = () =>
    requests.filter((r) => r.path.endsWith('/timeline')).at(-1)!.body as {
      item_key: number
      handover: Record<string, number | null> | null
      skipped: unknown
    }
  try {
    e.seek(20)
    await flush()
    // 4.2 s of quiet ending and 1.8 s of quiet intro (its fade, neither one's volume changing).
    const plain = { out_after_ms: null, out_ms: 0, in_after_ms: 0, in_ms: 0 }
    expect(said().handover).toMatchObject({ item_id: 501, from_ms: 0, ...plain })
    expect(said().handover!.at_ms! / 1000).toBeCloseTo(194, 0)
    // With a silent intro: when it takes over, too.
    e.setFades({ on: true, seconds: 10, onSkip: true, skipSeconds: 3, quietEnd: -12, quietStart: -12, silentIntro: true })
    e.seek(30)
    await flush()
    expect(said().handover).toMatchObject({ out_ms: 1000, in_ms: 300 })
    expect(said().handover!.in_after_ms).toBeGreaterThan(0)
    expect(said().handover!.out_after_ms).toBe(said().handover!.in_after_ms)
    // Moved to near its end, it plays out.
    e.seek(198)
    await flush()
    expect(said().handover).toMatchObject({ at_ms: 200_000, ...plain })
    expect(said().skipped).toBeNull()
    // Skipped with a fade: how long it took.
    e.next()
    await flush()
    expect(said()).toMatchObject({ item_key: 301, skipped: { out_ms: 3000 } })
  } finally {
    delete (HTMLMediaElement.prototype as { duration?: number }).duration
  }
})

it('starts the next track where a long quiet ending begins, and fades that ending out', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  served = queue(songs([300, 301]).map((s, i) => ({ ...s, album_item_key: 200 + i })) as Item[])
  rampsServed()
  // A minute of rain after the music (quiet for its last 60.1 s, at −12 dB).
  answers.set('/300/levels', {
    levels: [],
    start_ramp: [],
    end_ramp: [
      [-45, 0.25],
      [-44, 59.75],
      [-2, 60.25],
    ],
  })
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: true, quietEnd: -12, quietStart: -12 })
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  await flush()
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'setTimeout', 'clearTimeout', 'Date'] })
  try {
    const first = elements()[0]
    first.currentTime = 136
    first.dispatchEvent(new Event('timeupdate')) // (64 s left: loaded, but not yet)
    await vi.advanceTimersByTimeAsync(0)
    expect(elements().filter((x) => !x.paused)).toEqual([first])
    first.currentTime = 138.5
    first.dispatchEvent(new Event('timeupdate')) // (61.5 s left: the rain and the next’s intro)
    await vi.advanceTimersByTimeAsync(0)
    const second = elements().find((x) => x !== first)!
    expect(second.paused).toBe(false)
    expect(first.volume).toBeCloseTo(0.8)
    // (Said in the log, for dev mode's panel.)
    const { playerLog } = await import('./devLog')
    expect(
      playerLog().some((l) => /^In the quiet ending of .*: .* starts 61\.9 s before the end .*fades out over 10\.0 s/.test(l.text)),
    ).toBe(true)
    // Once the next one’s music comes in, the rain goes out over the 10 seconds set.
    vi.advanceTimersByTime(1900 + 5000)
    first.dispatchEvent(new Event('timeupdate'))
    expect(playingSrc(e)).toBe(301)
    expect(first.volume).toBeGreaterThan(0.1)
    expect(first.volume).toBeLessThan(0.75)
    expect(second.volume).toBeCloseTo(0.8)
    vi.advanceTimersByTime(5100)
    expect(first.paused).toBe(true)
    expect(first.getAttribute('src')).toBeNull()
    expect(playingSrc(e)).toBe(301)
    expect(playerLog().some((l) => l.text.startsWith('The long quiet ending of'))).toBe(true)
  } finally {
    vi.useRealTimers()
    delete (HTMLMediaElement.prototype as { duration?: number }).duration
  }
})

it('keeps the next track silent until it takes over, with a silent intro', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  served = queue(songs([300, 301]).map((s, i) => ({ ...s, album_item_key: 200 + i })) as Item[])
  rampsServed()
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: true, quietEnd: -12, quietStart: -12, silentIntro: true })
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  await flush()
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
  try {
    const first = elements()[0]
    first.currentTime = 194.5
    first.dispatchEvent(new Event('timeupdate'))
    await flush()
    const second = elements().find((x) => x !== first)!
    // It plays, but silently, while the one before is shown and heard.
    expect(second.paused).toBe(false)
    expect(second.volume).toBe(0)
    expect(first.volume).toBeCloseTo(0.8)
    vi.advanceTimersByTime(1700)
    first.dispatchEvent(new Event('timeupdate'))
    expect(second.volume).toBe(0)
    // Louder than the ending now: it comes in, and the one before goes out and is let go.
    vi.advanceTimersByTime(300)
    first.dispatchEvent(new Event('timeupdate'))
    expect(playingSrc(e)).toBe(301)
    vi.advanceTimersByTime(1100)
    expect(second.volume).toBeCloseTo(0.8)
    expect(first.paused).toBe(true)
    expect(first.getAttribute('src')).toBeNull()
  } finally {
    vi.useRealTimers()
    delete (HTMLMediaElement.prototype as { duration?: number }).duration
  }
})

it('starts the next track as the last ends when its ending isn’t known', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  served = queue(songs([300, 301]).map((s, i) => ({ ...s, album_item_key: 200 + i })) as Item[])
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: true })
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  await flush()
  const first = elements()[0]
  first.currentTime = 199.5
  first.dispatchEvent(new Event('timeupdate'))
  await flush()
  expect(elements().filter((x) => !x.paused)).toEqual([first])
  first.dispatchEvent(new Event('ended'))
  await flush()
  expect(playingSrc(e)).toBe(301)
  delete (HTMLMediaElement.prototype as { duration?: number }).duration
})

it('shows the track starting at once when Next is pressed during the overlap, without starting it again', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  served = queue(songs([300, 301, 302]).map((s, i) => ({ ...s, album_item_key: 200 + i })) as Item[])
  rampsServed()
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: false, quietEnd: -12, quietStart: -12 })
  await e.start(5, { kind: 'songs', item_keys: [300, 301, 302] })
  await flush()
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
  try {
    const first = elements()[0]
    first.currentTime = 195
    first.dispatchEvent(new Event('timeupdate'))
    await flush()
    const second = elements().find((x) => x !== first)!
    second.currentTime = 0.4
    expect(playingSrc(e)).toBe(300)
    e.next()
    await flush()
    expect(playingSrc(e)).toBe(301)
    expect(second.paused).toBe(false)
    expect(second.currentTime).toBe(0.4) // (not from the start again)
  } finally {
    vi.useRealTimers()
    delete (HTMLMediaElement.prototype as { duration?: number }).duration
  }
})

it('lets a track moved to near its end play out, rather than starting the next at once', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  served = queue(songs([300, 301]).map((s, i) => ({ ...s, album_item_key: 200 + i })) as Item[])
  rampsServed()
  const e = await engine()
  e.setFades({ on: true, seconds: 2, onSkip: true })
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  await flush()
  const first = elements()[0]
  first.dispatchEvent(new Event('durationchange'))
  expect(e.getPlayerState().duration).toBe(200)
  e.seek(199)
  first.currentTime = 199
  first.dispatchEvent(new Event('timeupdate'))
  await flush()
  expect(playingSrc(e)).toBe(300)
  expect(elements().filter((x) => !x.paused)).toEqual([first]) // (nothing fading in)
  // It ends: the next plays.
  first.dispatchEvent(new Event('ended'))
  await flush()
  expect(playingSrc(e)).toBe(301)
  delete (HTMLMediaElement.prototype as { duration?: number }).duration
})

it('skips talk at the start and end of tracks, as set, but not between tracks from one album', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  // 301 has talk at both edges, and 302 follows it on its album.
  served = queue([
    { ...songs([300])[0], album_item_key: 200, music_until: 190 },
    { ...songs([301], 501)[0], album_item_key: 201, music_from: 8, music_until: 180 },
    { ...songs([302], 502)[0], album_item_key: 201, music_from: 6 },
  ] as Item[])
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: false, skipTalk: true })
  await e.start(5, { kind: 'songs', item_keys: [300, 301, 302] })
  await flush()
  const first = elements()[0]
  first.currentTime = 150
  first.dispatchEvent(new Event('timeupdate'))
  await flush()
  expect(playingSrc(e)).toBe(300)
  // Its talk at the end begins: the next plays, from where its music starts.
  first.currentTime = 190
  first.dispatchEvent(new Event('timeupdate'))
  await flush()
  expect(playingSrc(e)).toBe(301)
  const { playerLog } = await import('./devLog')
  expect(playerLog().some((l) => l.text === 'Talk at the end of Radiohead · Song 300: skipped')).toBe(true)
  const second = elements().find((x) => x.getAttribute('src')?.includes('/301/'))!
  expect(second.paused).toBe(false)
  second.dispatchEvent(new Event('loadedmetadata'))
  expect(second.currentTime).toBe(8)
  // The talk goes out quickly, and that track's let go.
  await new Promise((r) => setTimeout(r, 400))
  expect(first.paused).toBe(true)
  // 302 follows it on its album: 301 plays to its end, and 302 from its start.
  second.currentTime = 185
  second.dispatchEvent(new Event('timeupdate'))
  await flush()
  expect(playingSrc(e)).toBe(301)
  second.dispatchEvent(new Event('ended'))
  await flush()
  expect(playingSrc(e)).toBe(302)
  const third = elements().find((x) => x.getAttribute('src')?.includes('/302/'))!
  third.currentTime = 0
  third.dispatchEvent(new Event('loadedmetadata'))
  expect(third.currentTime).toBe(0)
  delete (HTMLMediaElement.prototype as { duration?: number }).duration
})

it('plays talk at a track’s end that you move into, and all of it when skipping talk is off', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  served = queue([
    { ...songs([300])[0], album_item_key: 200, music_until: 190 },
    { ...songs([301], 501)[0], album_item_key: 201, music_from: 8 },
  ] as Item[])
  const e = await engine()
  e.setFades({ on: true, seconds: 10, onSkip: false, skipTalk: true })
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  await flush()
  const first = elements()[0]
  e.seek(192)
  first.dispatchEvent(new Event('timeupdate'))
  await flush()
  expect(playingSrc(e)).toBe(300)
  // Off: the next plays from its start.
  e.setFades({ on: true, seconds: 10, onSkip: false, skipTalk: false })
  first.dispatchEvent(new Event('ended'))
  await flush()
  expect(playingSrc(e)).toBe(301)
  // (It was loaded ahead from where its music starts: it's moved back to its start.)
  const second = elements().find((x) => x.getAttribute('src')?.includes('/301/'))!
  expect(second.currentTime).toBe(0)
  delete (HTMLMediaElement.prototype as { duration?: number }).duration
})

it('crossfades briefly when you skip', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  e.setFades({ on: true, seconds: 15, onSkip: true })
  await e.start(5, { kind: 'album', key: 200 })
  await flush()
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
  try {
    const first = elements()[0]
    e.next()
    await flush()
    expect(playingSrc(e)).toBe(301)
    expect(first.paused).toBe(false) // the song skipped fades out…
    vi.advanceTimersByTime(3100)
    expect(first.paused).toBe(true) // …over 3 seconds
  } finally {
    vi.useRealTimers()
  }
})

it('draws a fade with Web Audio, as one smooth curve, where it can', async () => {
  // (A stand-in AudioContext: what the chain is made of, and what’s asked of the fades.)
  const curves: { points: Float32Array; seconds: number }[] = []
  const node = () => {
    const n: Record<string, unknown> = { connect: (to: unknown) => to }
    n.gain = {
      value: 1,
      cancelScheduledValues: () => undefined,
      setTargetAtTime: () => undefined,
      setValueCurveAtTime: (points: Float32Array, _at: number, seconds: number) => curves.push({ points, seconds }),
    }
    n.frequency = { value: 0 }
    n.Q = { value: 0 }
    return n
  }
  class FakeContext {
    state = 'running'
    currentTime = 0
    destination = { channelCount: 2, maxChannelCount: 2 }
    createMediaElementSource = node
    createGain = node
    createChannelSplitter = node
    createChannelMerger = node
    createAnalyser = node
    createBiquadFilter = node
    createDynamicsCompressor = () => ({ ...node(), threshold: {}, knee: {}, ratio: {}, attack: {}, release: {} })
    resume = async () => undefined
  }
  vi.stubGlobal('AudioContext', FakeContext)
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  e.setFades({ on: true, seconds: 15, onSkip: true })
  await e.start(5, { kind: 'album', key: 200 })
  await flush()
  e.next()
  await flush()
  // The song skipped fades out, and the next fades in: each one curve, not steps.
  expect(curves.length).toBeGreaterThanOrEqual(2)
  for (const c of curves) expect(c.points.length).toBeGreaterThanOrEqual(Math.round(c.seconds * 60))
  expect(curves.some((c) => c.points[0] > 0.9 && c.points.at(-1)! < 0.05)).toBe(true) // (out)
  expect(curves.some((c) => c.points[0] < 0.05 && c.points.at(-1)! > 0.9)).toBe(true) // (in)
})

it('cuts straight over when skip fades are off', async () => {
  served = queue(songs([300, 301]))
  const e = await engine()
  e.setFades({ on: true, seconds: 15, onSkip: false })
  await e.start(5, { kind: 'album', key: 200 })
  await flush()
  const first = elements()[0]
  e.next()
  await flush()
  // The same deck plays the next song at once; nothing else is still sounding.
  expect(first.src).toContain('/tracks/301/stream')
  expect(elements().filter((x) => !x.paused)).toEqual([first])
})

it('autoplays a radio of the last track when an album ends: a station of our own, from that track', async () => {
  served = queue(songs([300, 301]))
  const e = await engine()
  e.setPlayerOptions({ autoplay: true, albums: 'radio' })
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  const play = HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>
  answers.set('/player/queues', () => (served = stationQueue(songs([320], 600), 'Song 301 radio')))
  for (let i = 0; i < 2; i++) {
    ;(play.mock.contexts.at(-1) as HTMLMediaElement).dispatchEvent(new Event('ended'))
    await flush()
    await flush()
  }
  const asked = requests
    .filter((r) => r.method === 'POST' && r.path.endsWith('/player/queues'))
    .map((r) => r.body as { kind: string; station?: { spec: { source: unknown } } })
  expect(asked.at(-1)!.kind).toBe('station')
  expect(asked.at(-1)!.station!.spec.source).toEqual({ kind: 'song', ref: 301 })
  expect(e.getPlayerState().label).toBe('Song 301 radio')
  expect(e.getPlayerState().autoplayed).toBe(true)
})

it('autoplays the artist’s next album when an album ends, and marks it as autoplay’s', async () => {
  served = queue(songs([300]))
  const e = await engine()
  e.setPlayerOptions({ autoplay: true, albums: 'next' })
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  expect(e.getPlayerState().autoplayed).toBe(false)
  answers.set('/player/albums/200/neighbour', { item_key: 201, title: 'OK Computer OKNOTOK', year: 2017 })
  ;((HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement).dispatchEvent(
    new Event('ended'),
  )
  await flush()
  await flush()
  const asked = requests.find((r) => r.path.endsWith('/neighbour'))
  // (Round again after the artist’s newest: the oldest.)
  expect(new URLSearchParams(asked!.search).get('wrap')).toBe('true')
  const made = requests.filter((r) => r.method === 'POST' && r.path.endsWith('/player/queues')).map((r) => r.body)
  expect(made.at(-1)).toMatchObject({ kind: 'album', key: 201 })
  expect(e.getPlayerState()).toMatchObject({ label: 'OK Computer OKNOTOK', autoplayed: true })
})

it('edits the queue: a track ahead moved or taken out (and put back), never the one playing', async () => {
  served = queue(songs([300, 301, 302, 303]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  const order = () => e.getPlayerState().items.map((x) => x.item_key)

  // Moved: 303 to straight after the playing one.
  served = queue(songs([300, 303, 301, 302]).map((x, i) => ({ ...x, item_id: [500, 503, 501, 502][i] })))
  const moving = e.moveQueueItem(503, 500)
  expect(order()).toEqual([300, 303, 301, 302]) // (at once)
  await moving
  const moved = requests.filter((r) => r.path.endsWith('/move')).map((r) => [r.path.split('/').at(-2), r.body])
  expect(moved).toEqual([['503', { after_item_id: 500 }]])

  // Taken out, then put back where it was.
  served = queue(songs([300, 303, 302]).map((x, i) => ({ ...x, item_id: [500, 503, 502][i] })))
  const gone = await e.removeQueueItem(501)
  expect(gone).toEqual({ itemKey: 301, after: 503 })
  expect(order()).toEqual([300, 303, 302])
  expect(requests.filter((r) => r.method === 'DELETE').map((r) => r.path.split('/').at(-1))).toEqual(['501'])
  await e.putBackInQueue(gone!.itemKey, gone!.after)
  const adds = requests.filter((r) => r.method === 'POST' && r.path.endsWith('/items')).map((r) => r.body)
  expect(adds.at(-1)).toEqual({ item_keys: [301], after_item_id: 503 })

  // Not the one playing.
  expect(await e.removeQueueItem(500)).toBeNull()
})

it('repeat turned on during the last track repeats the album, not autoplay', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  e.setPlayerOptions({ autoplay: true, albums: 'next' })
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  await e.jumpTo(502)
  await flush()
  expect(playingSrc(e)).toBe(302)
  e.cycleRepeat()
  expect(e.getPlayerState().repeat).toBe('all')
  answers.set('/player/albums/200/neighbour', { item_key: 201, title: 'OK Computer OKNOTOK', year: 2017 })
  ;((HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement).dispatchEvent(
    new Event('ended'),
  )
  await flush()
  await flush()
  expect(requests.some((r) => r.path.endsWith('/neighbour'))).toBe(false)
  const made = requests.filter((r) => r.method === 'POST' && r.path.endsWith('/player/queues')).map((r) => r.body)
  expect(made.at(-1)).toMatchObject({ kind: 'album', key: 200 })
  expect(e.getPlayerState()).toMatchObject({ label: 'OK Computer', autoplayed: false })
  e.cycleRepeat()
  e.cycleRepeat()
})

it('doesn’t autoplay after tracks picked one by one', async () => {
  served = queue(songs([300]))
  const e = await engine()
  e.setPlayerOptions({ autoplay: true, albums: 'next' })
  await e.start(5, { kind: 'songs', item_keys: [300] })
  await flush()
  ;((HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement).dispatchEvent(
    new Event('ended'),
  )
  await flush()
  expect(requests.some((r) => r.path.includes('/player/radio/') || r.path.endsWith('/neighbour'))).toBe(false)
  expect(e.getPlayerState().status).toBe('paused')
})

it('doesn’t autoplay when it’s off', async () => {
  served = queue(songs([300]))
  const e = await engine()
  e.setPlayerOptions({ autoplay: false, albums: 'next' })
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  ;((HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement).dispatchEvent(
    new Event('ended'),
  )
  await flush()
  expect(requests.some((r) => r.path.includes('/player/radio/'))).toBe(false)
  expect(e.getPlayerState().status).toBe('paused')
})

const library = {
  source: { kind: 'library' as const },
  dj: 'bridge' as const,
  left_out: [],
  dials: { popularity: 0, crowd: 0, rating: 0, energy: 0, heavy: 0 },
}
type Rules = { queue: 'shown' | 'next' | 'hidden'; skip: boolean; back: boolean }
const shown: Rules = { queue: 'shown', skip: true, back: true }

/** A queue a station plays, as the server answers it. */
function stationQueue(items: Item[], name = 'Real radio', spec: object = library, rules: Rules = shown, selected?: number) {
  return {
    ...queue(items, selected),
    station: { id: 9, name, spec: { own_dials: {}, instrument: null, without: [], ...spec }, rules, started_at: '2026-12-19T10:00:00Z' },
  }
}

/** Items marked as put in by someone (the station, a DJ, MOAR!). */
const by = (items: Item[], who: string) => items.map((x) => ({ ...x, added_by: who }))

const ended = () =>
  ((HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement).dispatchEvent(new Event('ended'))

it('plays a station the server keeps going, and keeps to its rules', async () => {
  // Its first track (the server picks it), and the next ones once it plays (one put in by the DJ).
  served = stationQueue(songs([300]), 'Real radio', library, { queue: 'next', skip: false, back: false })
  const e = await engine()
  await e.startStation(5, { id: 9, name: 'Real radio', spec: library, rules: { queue: 'next', skip: false, back: false } })
  await flush()
  const create = requests.find((r) => r.method === 'POST' && r.path.endsWith('/player/queues'))!
  expect(create.body).toMatchObject({ kind: 'station', station: { id: 9, name: 'Real radio', spec: { dj: 'bridge' } } })
  expect(e.getPlayerState()).toMatchObject({ status: 'playing', label: 'Real radio', radio: true, station: { name: 'Real radio' } })
  expect(requests.some((r) => r.path.includes('/radio/'))).toBe(false)
  // No skipping, no going back.
  e.next()
  e.previous()
  await flush()
  expect(playingSrc(e)).toBe(300)
  // Nor moving within the song: not ahead, not back.
  e.seek(60)
  expect(e.getPlayerState().position).toBe(0)
  expect(e.canSeek(60)).toBe(false)
  // Nor shuffling or repeating: it plays on as a radio does.
  e.cycleRepeat()
  await e.toggleShuffle()
  expect(e.getPlayerState()).toMatchObject({ repeat: 'off', shuffled: false })
  expect(requests.some((r) => r.path.endsWith('/shuffle'))).toBe(false)
  // The server puts more in as it hears the track started: the timeline says so, and the
  // queue's read again, with the DJ's marked.
  served = {
    ...stationQueue([...songs([300]), ...by(songs([301], 501), 'dj'), ...songs([302, 303], 502)], 'Real radio', library, {
      queue: 'next',
      skip: false,
      back: false,
    }),
    version: 2,
  }
  timelineVersion = 2
  e.seek(0)
  await flush()
  await flush()
  expect(e.getPlayerState()).toMatchObject({ version: 2, dj: [501] })
  expect(e.getPlayerState().items.map((x) => x.item_key)).toEqual([300, 301, 302, 303])
})

it('asks the server for more when a station’s queue runs out before it put more in', async () => {
  served = stationQueue(songs([300]))
  const e = await engine()
  await e.startStation(5, { id: 9, name: 'Real radio', spec: library, rules: shown })
  await flush()
  answers.set('/queues/77/station', () => (served = stationQueue(songs([300, 301]))))
  ended()
  await flush()
  await flush()
  await flush()
  const tunes = requests.filter((r) => r.path.endsWith('/queues/77/station'))
  expect(tunes.map((r) => r.body)).toEqual([{}])
  expect(playingSrc(e)).toBe(301)
})

it('says a station plays without its DJ and sound dials while the sound analysis isn’t there, unless it has none', async () => {
  served = stationQueue(songs([300, 301]))
  const e = await engine()
  e.setAnalysed(false)
  await e.startStation(5, { id: 9, name: 'Real radio', spec: library, rules: shown })
  expect(e.getPlayerState().note).toMatch(/^Sound analysis isn’t available yet/)
  // (Still asked for as it is: the server leaves them out, and the station keeps them.)
  const made = requests.findLast((r) => r.path.endsWith('/player/queues'))!.body as { station: { spec: { dj: string } } }
  expect(made.station.spec.dj).toBe('bridge')
  e.showNote('')
  // Nothing to leave out: nothing said.
  const plain = { ...library, dj: 'none' as const, dials: { ...library.dials, energy: 2, popularity: 1 } }
  await e.startStation(5, { id: 10, name: 'Plain', spec: plain, rules: shown })
  expect(e.getPlayerState().note).toBeFalsy()
  // Analysed: nothing said either.
  e.setAnalysed(true)
  await e.startStation(5, { id: 9, name: 'Real radio', spec: library, rules: shown })
  expect(e.getPlayerState().note).toBeFalsy()
})

it('says why a station has nothing to play', async () => {
  const e = await engine()
  refusals.set('/player/queues', 422)
  await e.startStation(5, { id: 9, name: 'Real radio', spec: library, rules: shown })
  expect(e.getPlayerState()).toMatchObject({ status: 'idle', station: null, radio: false })
  expect(e.getPlayerState().error).toBeTruthy()
})

it('on a radio, shuffle’s off and repeat is just off or this track; elsewhere it goes round all three', async () => {
  served = queue(songs([300, 301]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  e.cycleRepeat()
  expect(e.getPlayerState()).toMatchObject({ radio: false, repeat: 'all' })
  // A station: repeating all means nothing on it, so that’s off.
  served = stationQueue(songs([300, 301]))
  await e.startStation(5, { id: 9, name: 'Real radio', spec: library, rules: shown })
  expect(e.getPlayerState()).toMatchObject({ radio: true, repeat: 'off' })
  const repeats = () => [1, 2, 3].map(() => (e.cycleRepeat(), e.getPlayerState().repeat))
  expect(repeats()).toEqual(['one', 'off', 'one'])
  e.cycleRepeat()
  await e.toggleShuffle()
  expect(e.getPlayerState().shuffled).toBe(false)
  expect(requests.some((r) => r.path.endsWith('/shuffle'))).toBe(false)
  // One that isn’t kept: the same.
  await e.startStation(5, { id: null, name: 'Try it', spec: library, rules: shown })
  expect(repeats()).toEqual(['one', 'off', 'one'])
  await e.toggleShuffle()
  expect(requests.some((r) => r.path.endsWith('/shuffle'))).toBe(false)
  // And off the radio again, all three.
  e.cycleRepeat()
  served = queue(songs([300, 301]))
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  expect(e.getPlayerState().radio).toBe(false)
  expect(repeats()).toEqual(['all', 'one', 'off'])
})

it('turns a station’s dials: the server replaces what it picked further ahead', async () => {
  served = stationQueue(songs([300, 301, 302, 303]), 'Try it')
  const e = await engine()
  await e.startStation(5, { id: null, name: 'Try it', spec: library, rules: shown })
  await flush()
  const dials = { popularity: 2, crowd: 0, rating: 0, energy: 0, heavy: 0 }
  // (As turned at once; and kept so while the server's answer is on its way.)
  const turning = e.tuneStation({ dials })
  expect(e.getPlayerState().station!.spec.dials.popularity).toBe(2)
  served = stationQueue([...songs([300, 301]), ...songs([310, 311], 600)], 'Try it', { ...library, dials })
  await turning
  const tunes = requests.filter((r) => r.path.endsWith('/queues/77/station')).map((r) => r.body)
  expect(tunes).toEqual([{ dials }])
  expect(e.getPlayerState().items.map((x) => x.item_key)).toEqual([300, 301, 310, 311])
  expect(e.getPlayerState().station!.spec.dials.popularity).toBe(2)
  // Its DJ changed: sent the same way.
  served = stationQueue(songs([300, 301]), 'Try it', { ...library, dj: 'freeze' })
  await e.tuneStation({ dj: 'freeze' })
  expect(requests.filter((r) => r.path.endsWith('/queues/77/station')).at(-1)!.body).toEqual({ dj: 'freeze' })
  expect(e.getPlayerState().station!.spec.dj).toBe('freeze')
})

it('MOAR! asks the server for one more after the playing song, and after the MOAR! songs before it', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  // The first: right after the playing song.
  served = queue([...songs([300]), ...by(songs([310], 600), 'moar'), ...songs([301, 302], 501)])
  answers.set('/queues/77/moar', { queue: served, added: { item_key: 310, title: 'Lucky', artist: 'Radiohead' } })
  await e.moar()
  expect(requests.filter((r) => r.path.endsWith('/queues/77/moar')).map((r) => r.method)).toEqual(['POST'])
  expect(e.getPlayerState().moar).toEqual([600])
  expect(e.getPlayerState().note).toBe('MOAR! Radiohead · “Lucky” plays next')
  // The second: after the first MOAR! song (the server puts it there).
  served = queue([...songs([300]), ...by(songs([310, 311], 600), 'moar'), ...songs([301, 302], 501)])
  answers.set('/queues/77/moar', { queue: served, added: { item_key: 311, title: 'Airbag', artist: 'Radiohead' } })
  await e.moar()
  expect(e.getPlayerState().moar).toEqual([600, 601])
  expect(e.getPlayerState().note).toBe('MOAR! Radiohead · “Airbag” plays after the other MOAR! tracks')
  // Nothing new: said so.
  refusals.set('/queues/77/moar', 404)
  await e.moar()
  expect(e.getPlayerState().error).toBe('MOAR! has nothing new to add for this one.')
})

it('a DJ on what plays: the server puts it on the queue, and its tracks are marked', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  served = { ...queue([...songs([300]), ...by(songs([320], 600), 'dj'), ...songs([301, 302], 501)]), dj: 'bridge' }
  await e.setGuestDj('bridge')
  expect(requests.filter((r) => r.path.endsWith('/queues/77/dj')).map((r) => [r.method, r.body])).toEqual([['PUT', { dj: 'bridge' }]])
  expect(e.getPlayerState()).toMatchObject({ guestDj: 'bridge', dj: [600] })
  expect(requests.some((r) => r.path.includes('/radio/'))).toBe(false)
  expect(localStorage.getItem('humpback-guest-dj')).toBeNull()

  // Off: the server takes its tracks still to come out.
  served = queue(songs([300, 301, 302]))
  await e.setGuestDj(null)
  expect(requests.filter((r) => r.path.endsWith('/queues/77/dj')).at(-1)!.body).toEqual({ dj: null })
  expect(e.getPlayerState()).toMatchObject({ guestDj: null, dj: [] })
})

it('anything new starts without a DJ, unless one was chosen while nothing played', async () => {
  const made = () => requests.filter((r) => r.method === 'POST' && r.path.endsWith('/player/queues')).map((r) => r.body)
  const e = await engine()
  // The one chosen last (kept with the person's settings) isn't put on anything by itself.
  e.setPreferredDj('groupie')
  expect(e.getPlayerState().guestDj).toBeNull()
  expect(e.preferredGuestDj()).toBe('groupie')
  served = queue(songs([300, 301]))
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  expect(made().at(-1)).not.toHaveProperty('dj')
  expect(e.getPlayerState().guestDj).toBeNull()
  e.stop()

  // One chosen while nothing plays goes on what's started next, and only that.
  await e.setGuestDj('freeze')
  served = { ...queue(songs([300, 301])), dj: 'freeze' }
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  expect(made().at(-1)).toMatchObject({ dj: 'freeze' })
  expect(e.getPlayerState().guestDj).toBe('freeze')
  served = queue(songs([310, 311]))
  await e.start(5, { kind: 'album', key: 210 }, 'Kid A')
  expect(made().at(-1)).not.toHaveProperty('dj')
  expect(e.getPlayerState().guestDj).toBeNull()
})

it('the bridge with nothing to add because two already sound alike: the queue says so', async () => {
  served = { ...queue(songs([300, 301, 302])), dj: 'bridge', close: [{ after: 500, next: 501 }] }
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  expect(e.getPlayerState().close).toEqual([{ after: 500, next: 501 }])
  const items = e.getPlayerState().items
  expect([...e.closeEnoughBefore(items, e.getPlayerState().close, [])]).toEqual([501])
})

it('a "close enough" line: before the second of the two, while the first is still before it', async () => {
  const { closeEnoughBefore } = await engine()
  const items = songs([300, 301, 302, 303]) as Parameters<typeof closeEnoughBefore>[0]
  const close = [{ after: 500, next: 501 }]
  expect([...closeEnoughBefore(items, close, [])]).toEqual([501])
  // MOAR! between them: the line still goes before the second.
  const moar = [items[0], { ...items[3], item_id: 700 }, ...items.slice(1)]
  expect([...closeEnoughBefore(moar, close, [700])]).toEqual([501])
  // Moved apart: no line.
  expect([...closeEnoughBefore([items[0], items[2], items[1]], close, [])]).toEqual([])
  expect([...closeEnoughBefore(items.slice(1), close, [])]).toEqual([])
})

it('the DJ’s tracks come in as the server puts them in: the queue is read again when the timeline says it changed', async () => {
  served = { ...queue(songs([300, 301, 302])), dj: 'bridge' }
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  const reads = () => requests.filter((r) => r.method === 'GET' && r.path.endsWith('/queues/77')).length
  const before = reads()
  // The same version: nothing read.
  e.seek(10)
  await flush()
  expect(reads()).toBe(before)
  // Newer: read again.
  served = { ...queue([...songs([300]), ...by(songs([320], 600), 'dj'), ...songs([301, 302], 501)]), version: 3, dj: 'bridge' }
  timelineVersion = 3
  e.seek(20)
  await flush()
  await flush()
  expect(reads()).toBe(before + 1)
  expect(e.getPlayerState()).toMatchObject({ version: 3, dj: [600] })
  expect(e.getPlayerState().items.map((x) => x.item_key)).toEqual([300, 320, 301, 302])
})

it('resumes a saved station: the queue the server kept goes on as it was', async () => {
  served = stationQueue(
    songs([302, 303], 502),
    'Your library, tuned',
    { ...library, dj: 'arc' },
    { queue: 'next', skip: false, back: false },
    502,
  )
  const e = await engine()
  const station = {
    id: 9,
    name: 'Your library, tuned',
    spec: { ...library, dj: 'arc' as const },
    rules: { queue: 'next' as const, skip: false, back: false },
    played: [300, 301, 302, 303],
    elapsed_s: 1200,
  }
  const saved = { queueId: 55, itemId: 502, position: 30, label: 'Your library, tuned', source: null, songs: [302, 303], station }
  await e.resumeSession(5, saved)
  await flush()
  expect(e.getPlayerState()).toMatchObject({
    status: 'playing',
    label: 'Your library, tuned',
    station: { name: 'Your library, tuned', rules: { skip: false } },
  })
  expect(requests.some((r) => r.method === 'POST' && r.path.endsWith('/player/queues'))).toBe(false)
  // Its rules still hold.
  e.next()
  await flush()
  expect(playingSrc(e)).toBe(302)
  // Saving it again keeps it, with what it has played.
  expect(e.playingStation()).toMatchObject({ name: 'Your library, tuned', played: [302, 303] })
})

it('resumes a saved station whose queue has gone: it starts again from the track that was playing, with what it had played', async () => {
  const e = await engine()
  const station = {
    id: 9,
    name: 'Your library, tuned',
    spec: { ...library, dj: 'arc' as const },
    rules: { queue: 'next' as const, skip: false, back: false },
    played: [300, 301, 302, 303],
    elapsed_s: 1200,
  }
  refusals.set('/queues/55', 404)
  served = stationQueue(songs([302, 303], 900), 'Your library, tuned', { ...library, dj: 'arc' }, station.rules)
  await e.resumeSession(5, {
    queueId: 55,
    itemId: 502,
    position: 30,
    label: 'Your library, tuned',
    source: null,
    songs: [302, 303],
    station,
  })
  await flush()
  const made = requests.find((r) => r.method === 'POST' && r.path.endsWith('/player/queues'))!.body
  expect(made).toMatchObject({
    kind: 'station',
    item_keys: [302, 303],
    station: { name: 'Your library, tuned', played: [300, 301, 302, 303], elapsed_s: 1200 },
  })
  expect(e.getPlayerState()).toMatchObject({ status: 'playing', station: { name: 'Your library, tuned' } })
})

it('resuming something else lets a station go', async () => {
  served = stationQueue(songs([300, 301]))
  const e = await engine()
  await e.startStation(5, { id: 9, name: 'Real radio', spec: library, rules: shown })
  await flush()
  served = queue(songs([400, 401], 600))
  await e.resumeSession(5, {
    queueId: 56,
    itemId: 600,
    position: 0,
    label: 'OK Computer',
    source: { kind: 'album', key: 200 },
    songs: [400, 401],
  })
  await flush()
  expect(e.getPlayerState()).toMatchObject({ label: 'OK Computer', station: null, dj: [] })
  expect(e.playingStation()).toBeNull()
})

it('casts: the TV plays each song, here goes quiet, and taking it back picks up where it was', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  const local = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  ;(local as unknown as { currentTime: number }).currentTime = 42
  const tv = { load: vi.fn(async () => undefined), play: vi.fn(), pause: vi.fn(), seek: vi.fn(), volume: vi.fn() }
  await e.setRemote(tv)
  expect(local.paused).toBe(true)
  expect(tv.load).toHaveBeenLastCalledWith(expect.objectContaining({ item_key: 300 }), 42, true)
  expect(e.isCasting()).toBe(true)
  // The TV’s word goes.
  e.remoteState('playing')
  e.remoteTime(50)
  expect(e.getPlayerState()).toMatchObject({ status: 'playing', position: 50 })
  e.pause()
  expect(tv.pause).toHaveBeenCalled()
  e.seek(80)
  expect(tv.seek).toHaveBeenLastCalledWith(80)
  e.setVolume(0.5)
  expect(tv.volume).toHaveBeenLastCalledWith(0.5, false)
  // A song ends there: the next goes to the TV.
  e.remoteEnded()
  await flush()
  expect(tv.load).toHaveBeenLastCalledWith(expect.objectContaining({ item_key: 301 }), 0, true)
  // Back here: the same song and place, paused.
  e.remoteTime(12)
  await e.setRemote(null)
  expect(e.isCasting()).toBe(false)
  expect(e.getPlayerState()).toMatchObject({ index: 1, position: 12, status: 'paused' })
  // Stopped by the person: as it was, paused or playing.
  await e.setRemote(tv)
  e.remoteState('paused')
  await e.setRemote(null, true)
  expect(e.getPlayerState().status).toBe('paused')
  await e.setRemote(tv)
  e.remoteState('playing')
  e.remoteTime(20)
  await e.setRemote(null, true)
  await flush()
  expect(e.playingElement().paused).toBe(false)
  expect(e.getPlayerState().position).toBe(20)
})

it('plays each track as its now-playing screen while on AirPlay, from where it was', async () => {
  served = queue(songs([300, 301]))
  answers.set('/airplay', { base: 'http://music.local/api/cast/tv/KEY' })
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  const deck = () => e.playingElement()
  expect(deck().src).toContain('/api/libraries/5/player/tracks/300/stream?player=')
  await e.setAirPlayScreen(true)
  await flush()
  // A lossless file (FLAC): the screen with its sound as ALAC.
  expect(deck().src).toBe('http://music.local/api/cast/tv/KEY/300.mp4?l=1')
  expect(requests.filter((r) => r.path.endsWith('/airplay'))).toHaveLength(1)
  e.next()
  await flush()
  expect(deck().src).toBe('http://music.local/api/cast/tv/KEY/301.mp4?l=1')
  // Off again: the stream, as before.
  await e.setAirPlayScreen(false)
  expect(deck().src).toContain('/api/libraries/5/player/tracks/301/stream?player=')
})

it('levels loudness by the volume where there is no Web Audio: down, never up past full', async () => {
  served = queue([
    { item_id: 600, item_key: 300, title: 'Loud', codec: 'flac', duration_ms: 1000, gain: -6.0206, peak: 1 },
    { item_id: 601, item_key: 301, title: 'Quiet', codec: 'flac', duration_ms: 1000, gain: 6, peak: 0.5 },
  ])
  const e = await engine()
  e.setFades({ on: false, seconds: 15, onSkip: false }) // (no fade in to wait for)
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  const el = () => e.playingElement()
  expect(el().volume).toBeCloseTo(0.8, 5) // (the player’s volume)
  e.setLevelling({ on: true, preamp: 0, limiter: true, dsd: 0, headroom: 0, downmix: false })
  expect(el().volume).toBeCloseTo(0.4, 3) // (-6 dB)
  e.next()
  await flush()
  expect(el().volume).toBeCloseTo(0.8, 5) // (it can’t be turned up this way)
  e.setLevelling({ on: false, preamp: 0, limiter: true, dsd: 0, headroom: 0, downmix: false })
})

it('turns the equaliser’s bands in the sound chain, with a limiter while anything is up', async () => {
  // (A stand-in AudioContext that keeps what each band and gain was last set to.)
  const filters: { type: string; frequency: { value: number }; gain: { value: number } }[] = []
  const gains: { gain: { value: number } }[] = []
  const param = () => {
    const p = {
      value: 1,
      cancelScheduledValues: () => undefined,
      setValueCurveAtTime: () => undefined,
      setTargetAtTime: (v: number) => void (p.value = v),
    }
    return p
  }
  const node = () => ({ connect: (to: unknown) => to, gain: param(), frequency: { value: 0 }, Q: { value: 0 }, type: '' })
  const limiter = {
    ...node(),
    threshold: { value: 0 },
    knee: { value: 0 },
    ratio: { value: 0 },
    attack: { value: 0 },
    release: { value: 0 },
  }
  class FakeContext {
    state = 'running'
    currentTime = 0
    destination = { channelCount: 2, maxChannelCount: 2 }
    createMediaElementSource = node
    createGain = () => {
      const n = node()
      gains.push(n)
      return n
    }
    createChannelSplitter = node
    createChannelMerger = node
    createAnalyser = node
    createBiquadFilter = () => {
      const n = node()
      filters.push(n)
      return n
    }
    createDynamicsCompressor = () => limiter
    resume = async () => undefined
  }
  vi.stubGlobal('AudioContext', FakeContext)
  served = queue(songs([300, 301]))
  const e = await engine()
  const eq = await import('./equaliser')
  e.setLevelling({ on: false, preamp: 0, limiter: false, dsd: 0, headroom: 0, downmix: false })
  await e.start(5, { kind: 'songs', item_keys: [300, 301] })
  await flush()
  expect(filters).toHaveLength(0) // (off: the sound isn’t taken through Web Audio for it)
  expect(e.equalised()).toBe(false)

  eq.setEqualiser({ on: true, preamp: -6, gains: [6, 4, 2, 0, 0, 0, 0, 0, 0, -3] })
  const bands = filters.filter((f) => f.type !== 'highpass' && f.type !== 'lowpass')
  expect(bands.map((b) => b.type)).toEqual(['lowshelf', ...Array(8).fill('peaking'), 'highshelf'])
  expect(bands.map((b) => b.frequency.value)).toEqual([...eq.BANDS])
  expect(bands.map((b) => b.gain.value)).toEqual([6, 4, 2, 0, 0, 0, 0, 0, 0, -3])
  const pre = gains[0] // (made first: both decks go into it)
  expect(pre.gain.value).toBeCloseTo(0.501, 2) // (-6 dB)
  expect(e.equalised()).toBe(true)
  expect(limiter.ratio.value).toBe(1) // (nothing ends up above where it was: no limiter)

  eq.setEqualiser({ on: true, preamp: 0, gains: [6, 4, 2, 0, 0, 0, 0, 0, 0, -3] })
  expect(limiter.ratio.value).toBe(20)
  expect(limiter.threshold.value).toBe(-1)

  // Off: the bands stay where they are in the chain, flat.
  eq.setEqualiser({ on: false, preamp: 0, gains: [6, 4, 2, 0, 0, 0, 0, 0, 0, -3] })
  expect(bands.every((b) => b.gain.value === 0)).toBe(true)
  expect(pre.gain.value).toBe(1)
  expect(limiter.ratio.value).toBe(1)
  expect(e.equalised()).toBe(false)
})

it('leaves Safari’s sound alone, so AirPlay keeps working', async () => {
  const made = vi.fn()
  vi.stubGlobal(
    'AudioContext',
    class {
      constructor() {
        made()
      }
    },
  )
  vi.stubGlobal('WebKitPlaybackTargetAvailabilityEvent', class {})
  const e = await engine()
  const eq = await import('./equaliser')
  eq.setEqualiser({ on: true, preamp: 0, gains: [6, 0, 0, 0, 0, 0, 0, 0, 0, 0] })
  expect(made).not.toHaveBeenCalled()
  expect(e.equaliserWorks()).toBe(false)
  expect(e.equalised()).toBe(false)
})

it('goes back to what played before something else was started, where it was, and back again', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  expect(e.getPlayerState().previous).toBeNull()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  // (Nothing was playing before the album: nothing to go back to.)
  expect(e.getPlayerState().previous).toBeNull()
  e.next()
  await flush()
  expect(playingSrc(e)).toBe(301)
  // Another album, by mistake.
  served = { ...queue(songs([900, 901], 700)), queue_id: 88 }
  await e.start(5, { kind: 'album', key: 201 }, 'Dummy')
  await flush()
  expect(e.getPlayerState()).toMatchObject({ label: 'Dummy', previous: { label: 'OK Computer' } })
  // Back: the queue for the album, at the track it was on.
  served = queue(songs([300, 301, 302]), 501)
  requests.length = 0
  await e.goBack()
  await flush()
  expect(requests.some((r) => r.method === 'GET' && r.path.endsWith('/queues/77'))).toBe(true)
  expect(e.getPlayerState()).toMatchObject({ label: 'OK Computer', radio: false, status: 'playing', previous: { label: 'Dummy' } })
  expect(playingSrc(e)).toBe(301)
})
