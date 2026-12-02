import { afterEach, beforeEach, expect, it, vi } from 'vitest'

/**
 * The engine against a fake server (fetch) and fake audio elements (jsdom has no playback):
 * playing makes them fire `playing`, pausing fires `pause`, and a test ends a song with
 * `ended`.
 */

type Item = { item_id: number; rating_key: number; title: string; codec: string; duration_ms: number }

const songs = (keys: number[], first = 500): Item[] =>
  keys.map((k, i) => ({ item_id: first + i, rating_key: k, title: `Song ${k}`, codec: 'flac', duration_ms: 200_000 }))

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
      album_rating_key: 200,
      artist_rating_key: 100,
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

let served: ReturnType<typeof queue>
const requests: { method: string; path: string; body: unknown; player: string | null }[] = []

const fetchMock = vi.fn(async (input: Request) => {
  const url = new URL(input.url)
  const body = input.method === 'GET' ? null : await input.clone().json().catch(() => null)
  requests.push({ method: input.method, path: url.pathname, body, player: input.headers.get('x-plekstender-player') })
  if (url.pathname.endsWith('/timeline')) return new Response(null, { status: 204 })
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
  vi.stubGlobal('fetch', fetchMock)
  const proto = HTMLMediaElement.prototype
  Object.defineProperty(proto, 'paused', { configurable: true, get() { return m(this).paused } })
  Object.defineProperty(proto, 'currentTime', {
    configurable: true,
    get() { return m(this).time },
    set(v: number) { m(this).time = v },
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

/** The audio element that's playing (the one whose song is the current one). */
function playingSrc(e: Awaited<ReturnType<typeof engine>>) {
  return e.getPlayerState().items[e.getPlayerState().index]?.rating_key
}

it('plays an album, hands over to the next song, and tells Plex', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  await flush()
  const create = requests.find((r) => r.method === 'POST' && r.path.endsWith('/player/queues'))!
  expect(create.body).toEqual({ kind: 'album', key: 200, shuffle: false })
  expect(create.player).toMatch(/^[A-Za-z0-9-]{8,64}$/)
  expect(e.getPlayerState()).toMatchObject({ status: 'playing', index: 0, label: 'OK Computer', serverId: 5 })
  const audio = document.querySelectorAll('audio') // (not in the page: the engine keeps its own)
  expect(audio).toHaveLength(0)
  expect(requests.some((r) => r.path.endsWith('/timeline') && (r.body as { state: string }).state === 'playing')).toBe(true)

  // The song ends: the next one plays, and Plex hears the first one stopped at its end.
  const el = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  expect(el.src).toContain('/api/servers/5/player/tracks/300/stream?player=')
  el.dispatchEvent(new Event('ended'))
  await flush()
  expect(playingSrc(e)).toBe(301)
  const stopped = requests.filter((r) => r.path.endsWith('/timeline') && (r.body as { state: string }).state === 'stopped')
  expect(stopped[0].body).toMatchObject({ rating_key: 300, time_ms: 200_000, queue_id: 77, item_id: 500 })
})

it('goes back a song early on, and to the start of the song later', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'songs', rating_keys: [300, 301, 302] })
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

it('repeats a song, and stops at the end of the queue', async () => {
  served = queue(songs([300, 301]))
  const e = await engine()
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

it("skips a song the browser can't play", async () => {
  served = queue([...songs([300]), { item_id: 600, rating_key: 301, title: 'Lossless', codec: 'alac', duration_ms: 1000 }, ...songs([302], 700)])
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  e.next()
  await flush()
  expect(playingSrc(e)).toBe(302)
  expect(e.getPlayerState().error).toContain("can't play Lossless (ALAC)")
})

it('stops and closes, and comes back paused after a reload', async () => {
  served = queue(songs([300, 301, 302]))
  let e = await engine()
  await e.start(5, { kind: 'album', key: 200 }, 'OK Computer')
  e.next()
  await flush()
  e.seek(42)
  e.pause()
  const kept = JSON.parse(localStorage.getItem('plekstender-player')!)
  expect(kept).toMatchObject({ serverId: 5, queueId: 77, itemId: 501, position: 42, label: 'OK Computer' })

  // A reload: the same queue, at the same song and place, paused.
  vi.resetModules()
  served = queue(songs([300, 301, 302]), 501)
  e = await engine()
  await e.restore()
  expect(e.getPlayerState()).toMatchObject({ status: 'paused', index: 1, position: 42, queueId: 77 })

  e.stop()
  expect(e.getPlayerState()).toMatchObject({ status: 'idle', items: [], serverId: null })
  expect(JSON.parse(localStorage.getItem('plekstender-player')!).queueId).toBeUndefined()
})

it('tries a song again once before skipping it', async () => {
  served = queue(songs([300, 301, 302]))
  const e = await engine()
  await e.start(5, { kind: 'album', key: 200 })
  const el = (HTMLMediaElement.prototype.play as ReturnType<typeof vi.fn>).mock.contexts.at(-1) as HTMLMediaElement
  el.dispatchEvent(new Event('error')) // a moment's failure: the same song again
  await flush()
  expect(playingSrc(e)).toBe(300)
  expect(e.getPlayerState().error).toBeNull()
  el.dispatchEvent(new Event('error')) // and again: skipped
  await flush()
  expect(playingSrc(e)).toBe(301)
  expect(e.getPlayerState().error).toContain("Song 300 couldn't be played")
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

it('fades a song into the next near its end, and lets the old one go once faded', async () => {
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', { configurable: true, get: () => 200 })
  // Two songs from different albums (an album's are played gapless).
  served = queue(songs([300, 301]).map((s, i) => ({ ...s, album_rating_key: 200 + i })) as Item[])
  const e = await engine()
  e.setFades({ on: true, seconds: 2, onSkip: true })
  await e.start(5, { kind: 'songs', rating_keys: [300, 301] })
  await flush()
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
  try {
    const first = elements()[0]
    first.currentTime = 199
    first.dispatchEvent(new Event('timeupdate')) // (loads the next song, and it's time to fade)
    await flush()
    expect(playingSrc(e)).toBe(301)
    expect(first.paused).toBe(false) // still playing, fading out
    vi.advanceTimersByTime(1000)
    expect(first.volume).toBeLessThan(0.8)
    expect(first.volume).toBeGreaterThan(0)
    vi.advanceTimersByTime(1200)
    expect(first.paused).toBe(true) // faded out, let go
    expect(first.getAttribute('src')).toBeNull()
    const second = elements().find((x) => x !== first)!
    expect(second.volume).toBeCloseTo(0.8)
  } finally {
    vi.useRealTimers()
    delete (HTMLMediaElement.prototype as { duration?: number }).duration
  }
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

it("cuts straight over when skip fades are off", async () => {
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
