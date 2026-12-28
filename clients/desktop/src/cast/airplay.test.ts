import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CastEvent, CastTrack } from '../bridge'
import { AirPlay, placeName, type AirPlayState } from './airplay'

const TRACK: CastTrack = {
  url: 'https://music.example.com/a',
  contentType: 'audio/flac',
  cover: null,
  title: '',
  artist: '',
  album: '',
  itemKey: 7,
}
const AT = { x: 1, y: 2, width: 3, height: 4 }

describe('AirPlay', () => {
  let state: AirPlayState
  let asked: Record<string, unknown>[]
  let events: CastEvent[]
  let air: AirPlay
  const wait = (ms = 250) => vi.advanceTimersByTimeAsync(ms)
  /** The person opens the picker and chooses ('': this Mac; undefined: macOS doesn't say). */
  async function choose(device: string | undefined) {
    air.pick(Buffer.alloc(8), AT)
    state.picking = true
    await wait()
    state = { ...state, picking: false, closed: state.closed + 1, device }
    await wait()
  }
  beforeEach(() => {
    vi.useFakeTimers()
    state = { picking: false, closed: 0, device: '', load: 0, ready: false, failed: false, finished: false, status: 'paused', time: 0 }
    asked = []
    events = []
    air = new AirPlay(
      {
        send: (ask) => {
          const a = JSON.parse(ask) as Record<string, unknown>
          asked.push(a)
          if (a.do === 'load')
            state = { ...state, load: a.load as number, ready: false, failed: false, finished: false, status: 'buffering' }
        },
        state: () => JSON.stringify(state),
      },
      (e) => events.push(e),
    )
  })
  afterEach(() => vi.useRealTimers())

  it('starts once a speaker’s chosen, and says which', async () => {
    await choose('Kitchen')
    expect(asked).toEqual([{ do: 'pick', ...AT }])
    expect(events).toEqual([{ kind: 'casting', target: { id: 'airplay', name: 'Kitchen', model: 'AirPlay', screen: false } }])
    await choose('Bedroom')
    expect(events.at(-1)).toMatchObject({ kind: 'casting', target: { name: 'Bedroom' } })
  })

  it('calls a pair or a group by its speakers, never by macOS’s own name for it', () => {
    const own = 'APEndpointAggregate-SM-[0x0135]'
    expect(placeName({ device: 'Kitchen', names: ['Kitchen'] })).toBe('Kitchen')
    expect(placeName({ device: own, names: ['Kitchen', 'Bedroom'] })).toBe('Kitchen + Bedroom')
    expect(placeName({ device: own, names: ['Kitchen', 'Kitchen'] })).toBe('Kitchen')
    expect(placeName({ device: 'Living room', names: [own] })).toBe('Living room')
    expect(placeName({ device: own, names: [own] })).toBe('AirPlay')
  })

  it('does nothing when none is, and stops asking', async () => {
    await choose('')
    await wait(4000)
    expect(events).toEqual([])
    expect(vi.getTimerCount()).toBe(0)
  })

  it('goes by the picker when macOS doesn’t say where', async () => {
    await choose(undefined)
    expect(events).toMatchObject([{ kind: 'casting', target: { name: 'AirPlay' } }])
    await wait(5000)
    expect(events).toHaveLength(1)
  })

  it('plays, tells where it is, and says when it’s finished', async () => {
    await choose('Kitchen')
    let done = false
    void air.load(TRACK, 12, true).then(() => (done = true))
    expect(asked.at(-1)).toEqual({ do: 'load', load: 1, url: TRACK.url, type: 'audio/flac', at: 12, play: true })
    await wait()
    expect(done).toBe(false)
    state = { ...state, ready: true, status: 'playing', time: 12.1 }
    await wait()
    expect(done).toBe(true)
    expect(events.at(-1)).toEqual({ kind: 'playing', state: 'playing', time: 12.1 })
    const told = events.length
    await wait(2000)
    expect(events.length - told).toBeGreaterThanOrEqual(3)
    expect(events.length - told).toBeLessThanOrEqual(4)
    state = { ...state, status: 'paused', finished: true }
    await wait(1000)
    expect(events.filter((e) => e.kind === 'finished')).toHaveLength(1)
    expect(events.at(-1)).toEqual({ kind: 'finished' })
  })

  it('says when a track can’t be played', async () => {
    await choose('Kitchen')
    const failed = expect(air.load(TRACK, 0, true)).rejects.toThrow('couldn’t')
    state.failed = true
    await wait()
    await failed
  })

  it('ends when this Mac’s chosen again, not between two speakers', async () => {
    await choose('Kitchen')
    state.device = ''
    await wait(400)
    state.device = 'Bedroom'
    await wait()
    expect(events.map((e) => e.kind)).toEqual(['casting', 'casting'])
    await choose('')
    await wait(1000)
    expect(events.at(-1)).toEqual({ kind: 'over', why: 'stopped' })
    expect(asked.at(-1)).toEqual({ do: 'stop' })
    expect(vi.getTimerCount()).toBe(0)
  })

  it('says so when the speaker’s gone by itself', async () => {
    await choose('Kitchen')
    await wait(5000)
    state.device = ''
    await wait(1500)
    expect(events.at(-1)).toEqual({ kind: 'over', why: 'ended' })
  })

  it('stops', async () => {
    await choose('Kitchen')
    await air.stop()
    expect(events.at(-1)).toEqual({ kind: 'over', why: 'stopped' })
    expect(air.device).toBeNull()
  })
})
