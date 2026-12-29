import { Duplex } from 'node:stream'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { CastEvent, CastTrack } from '../bridge'
import { isReceiver, level, placeAsked, trackAsked } from './asked'
import { devicesIn, isLocal, question, type CastDevice } from './find'
import { AUTH, NotGenuine } from './genuine'
import { packed, reader, unpacked, type CastMessage } from './message'
import { CastSession } from './session'

const name = (text: string) =>
  Buffer.concat([...text.split('.').map((p) => Buffer.concat([Buffer.from([Buffer.byteLength(p)]), Buffer.from(p)])), Buffer.from([0])])
function record(at: Buffer, type: number, data: Buffer) {
  const head = Buffer.alloc(10)
  head.writeUInt16BE(type, 0)
  head.writeUInt16BE(1, 2)
  head.writeUInt32BE(120, 4)
  head.writeUInt16BE(data.length, 8)
  return Buffer.concat([at, head, data])
}
function answer(records: Buffer[]) {
  const head = Buffer.alloc(12)
  head.writeUInt16BE(0x8400, 2)
  head.writeUInt16BE(records.length, 6)
  return Buffer.concat([head, ...records])
}
const SERVICE = '_googlecast._tcp.local'
const texts = (...pairs: string[]) => Buffer.concat(pairs.map((p) => Buffer.concat([Buffer.from([Buffer.byteLength(p)]), Buffer.from(p)])))
const port = (n: number, host: string) => Buffer.concat([Buffer.from([0, 0, 0, 0, n >> 8, n & 255]), name(host)])
/** A Chromecast's answer, its names pointing back as they do. */
function tv(extra: string[] = []) {
  const pointer = Buffer.from([0xc0, 12]) // (the service's name, at the start of the first record)
  const own = Buffer.concat([Buffer.from([2]), Buffer.from('tv'), pointer])
  return answer([
    record(name(SERVICE), 12, own),
    record(own, 16, texts('id=abc123', 'fn=Living room', 'md=Chromecast', ...extra)),
    record(own, 33, port(8009, 'tv.local')),
    record(name('tv.local'), 1, Buffer.from([192, 168, 1, 20])),
  ])
}

describe('finding Chromecasts', () => {
  it('asks who has the service', () => {
    expect(question().subarray(12)).toEqual(Buffer.concat([name(SERVICE), Buffer.from([0, 12, 0, 1])]))
  })
  it('reads an answer', () => {
    expect(devicesIn(tv(['ca=4101']))).toEqual([
      { id: 'abc123', name: 'Living room', model: 'Chromecast', address: '192.168.1.20', port: 8009, screen: true },
    ])
    expect(devicesIn(tv(['ca=2052']))[0].screen).toBe(false)
  })
  it('takes nothing from what isn’t one', () => {
    expect(devicesIn(question())).toEqual([])
    expect(devicesIn(answer([record(name('_airplay._tcp.local'), 12, name('tv._airplay._tcp.local'))]))).toEqual([])
    const whole = tv()
    for (let n = 0; n < whole.length; n++) expect(devicesIn(whole.subarray(0, n))).toEqual([])
    // (A name that points at itself.)
    expect(devicesIn(answer([record(Buffer.from([0xc0, 12]), 12, Buffer.from([0]))]))).toEqual([])
  })
  it('believes only addresses on the local network', () => {
    for (const a of ['10.0.0.4', '172.16.0.1', '192.168.1.20', '169.254.3.3']) expect(isLocal(a)).toBe(true)
    for (const a of ['8.8.8.8', '172.32.0.1', '127.0.0.1', 'tv.local']) expect(isLocal(a)).toBe(false)
  })
})

describe('the messages', () => {
  const message: CastMessage = { from: 'sender-0', to: 'receiver-0', namespace: 'urn:x', text: JSON.stringify({ a: 'é'.repeat(300) }) }
  it('come back as they were, however they’re cut up', () => {
    const heard: CastMessage[] = []
    const read = reader((m) => heard.push(m))
    const data = Buffer.concat([packed(message), packed({ ...message, text: '{}' })])
    for (const byte of data) read(Buffer.from([byte]))
    expect(heard).toEqual([message, { ...message, text: '{}' }])
  })
  it('are as the protocol has them', () => {
    expect(packed({ from: 'a', to: 'b', namespace: 'c', text: 'd' }).toString('hex')).toBe(
      '00000010' + '0800' + '120161' + '1a0162' + '220163' + '2800' + '320164',
    )
  })
  it('stop at what isn’t one', () => {
    expect(() => reader(() => undefined)(Buffer.from([0xff, 0xff, 0xff, 0xff]))).toThrow()
    expect(() => unpacked(Buffer.from([0x12, 0x7f, 0x61]))).toThrow()
    expect(unpacked(Buffer.from([0x08, 0x00]))).toBeNull()
  })
})

describe('what Play asks for', () => {
  it('is checked', () => {
    expect(isReceiver('31F5A9DE')).toBe(true)
    expect(isReceiver('https://x')).toBe(false)
    expect(trackAsked({ url: 'file:///etc/passwd', itemKey: 1 })).toBeNull()
    expect(trackAsked({ url: 'https://music.example.com/a', itemKey: 1, cover: 'javascript:1', title: 5 })).toEqual({
      url: 'https://music.example.com/a',
      contentType: 'audio/mpeg',
      cover: null,
      title: '',
      artist: '',
      album: '',
      itemKey: 1,
    })
    expect(placeAsked({ x: 1, y: 2, width: 3, height: 4 }, 2)).toEqual({ x: 2, y: 4, width: 6, height: 8 })
    expect(placeAsked({ x: 1 }, 1)).toBeNull()
    expect([level(2), level(-1), level(NaN), level(0.4)]).toEqual([1, 0, 0, 0.4])
  })
})

const DEVICE: CastDevice = { id: 'abc123', name: 'Living room', model: null, address: '192.168.1.20', port: 8009, screen: true }
const TRACK: CastTrack = {
  url: 'https://music.example.com/a',
  contentType: 'audio/flac',
  cover: null,
  title: 'One',
  artist: 'Two',
  album: 'Three',
  itemKey: 7,
}
type Told = { to: string; type: string; requestId?: number } & Record<string, unknown>

/** A stand-in Chromecast on the other end of the line. */
class FakeTV extends Duplex {
  told: Told[] = []
  said: string[] = []
  answers = true
  proves = true
  asked = 0
  quiet = false
  private media = 0
  private read1 = reader((m) => this.take(m))
  _read() {}
  _write(data: Buffer, _: string, done: () => void) {
    this.read1(data)
    done()
  }
  send(from: string, ns: string, body: unknown) {
    this.push(packed({ from, to: '*', namespace: ns, text: typeof body === 'string' ? body : JSON.stringify(body) }))
  }
  running(requestId = 0, id = '31F5A9DE') {
    this.send('receiver-0', 'urn:x-cast:com.google.cast.receiver', {
      type: 'RECEIVER_STATUS',
      requestId,
      status: { applications: [{ appId: id, sessionId: `s-${id}`, transportId: `t-${id}` }] },
    })
  }
  status(state: string, more: object = {}, requestId = 0, id = this.media) {
    this.send('t-31F5A9DE', 'urn:x-cast:com.google.cast.media', {
      type: 'MEDIA_STATUS',
      requestId,
      status: [{ mediaSessionId: id, playerState: state, ...more }],
    })
  }
  types() {
    return this.told.map((t) => t.type).filter((t) => t !== 'PING')
  }
  getPeerCertificate() {
    return { raw: Buffer.from('its certificate') }
  }
  private take({ to, namespace, text }: CastMessage) {
    if (namespace === AUTH) {
      this.asked++
      if (this.proves) this.push(packed({ from: 'receiver-0', to: '*', namespace, bytes: Buffer.from('proof') }))
      return
    }
    if (text === undefined) return
    if (namespace === 'urn:x-cast:com.plekstender.app') return void this.said.push(text)
    const m = { to, ...(JSON.parse(text) as object) } as Told
    this.told.push(m)
    if (m.type === 'PING' && !this.quiet) this.send('receiver-0', 'urn:x-cast:com.google.cast.tp.heartbeat', { type: 'PONG' })
    if (!this.answers) return
    if (m.type === 'LAUNCH') {
      this.running(0, 'CA5E8412') // (what was on before)
      this.running(m.requestId)
    }
    if (m.type === 'LOAD') {
      this.media++
      this.status('BUFFERING', { currentTime: m.currentTime }, m.requestId)
    }
  }
}

describe('casting', () => {
  let tvs: FakeTV
  let events: CastEvent[]
  let session: CastSession
  const settle = () => vi.advanceTimersByTimeAsync(0)
  beforeEach(() => {
    vi.useFakeTimers()
    tvs = new FakeTV()
    events = []
    session = new CastSession(
      DEVICE,
      (e) => events.push(e),
      () => tvs,
      (answer, _, line) => {
        if (String(answer) !== 'proof' || String(line) !== 'its certificate') throw new NotGenuine()
      },
    )
  })
  afterEach(() => {
    void session.stop()
    vi.useRealTimers()
  })

  it('starts the receiver and connects to it', async () => {
    await session.start('31F5A9DE')
    expect(tvs.types()).toEqual(['CONNECT', 'LAUNCH', 'CONNECT'])
    expect(tvs.told.at(-1)!.to).toBe('t-31F5A9DE')
  })

  it('plays a track, and tells where it is as it plays', async () => {
    await session.start('31F5A9DE')
    await session.load(TRACK, 30, true)
    expect(tvs.told.at(-1)).toMatchObject({
      type: 'LOAD',
      currentTime: 30,
      autoplay: true,
      media: { contentId: TRACK.url, contentType: 'audio/flac', metadata: { title: 'One' }, customData: { itemKey: 7 } },
    })
    expect(events).toEqual([{ kind: 'playing', state: 'buffering', time: 30 }])
    tvs.status('PLAYING', { currentTime: 30 })
    await vi.advanceTimersByTimeAsync(2000)
    const last = events.at(-1) as { state: string; time: number }
    expect(last.state).toBe('playing')
    expect(last.time).toBeGreaterThan(31.4)
    expect(last.time).toBeLessThanOrEqual(32)
    session.pause()
    expect(tvs.told.at(-1)).toMatchObject({ type: 'PAUSE', mediaSessionId: 1, to: 't-31F5A9DE' })
    tvs.status('PAUSED', { currentTime: 32 })
    await settle()
    const paused = events.length
    await vi.advanceTimersByTimeAsync(2000)
    expect(events).toHaveLength(paused)
    expect(events.at(-1)).toEqual({ kind: 'playing', state: 'paused', time: 32 })
  })

  it('says when a track finished, not when another took its place', async () => {
    await session.start('31F5A9DE')
    await session.load(TRACK, 0, true)
    const next = session.load(TRACK, 0, true)
    tvs.status('IDLE', { idleReason: 'INTERRUPTED' }, 0, 1)
    tvs.status('IDLE', { idleReason: 'FINISHED' }, 0, 1)
    await next
    tvs.status('IDLE', { idleReason: 'FINISHED' }, 0, 1)
    await settle()
    expect(events.map((e) => e.kind)).not.toContain('finished')
    tvs.status('IDLE', { idleReason: 'FINISHED' })
    await settle()
    expect(events.at(-1)).toEqual({ kind: 'finished' })
  })

  it('a refused track fails, a replaced one doesn’t, and the next still plays', async () => {
    await session.start('31F5A9DE')
    tvs.answers = false
    const no = (type: string) => tvs.send('t-31F5A9DE', 'urn:x-cast:com.google.cast.media', { type, requestId: tvs.told.at(-1)!.requestId })
    const refused = expect(session.load(TRACK, 0, true)).rejects.toThrow('LOAD_FAILED')
    no('LOAD_FAILED')
    await refused
    const first = session.load(TRACK, 0, true)
    const cancelled = tvs.told.at(-1)!.requestId
    tvs.answers = true
    const second = session.load(TRACK, 5, true)
    tvs.send('t-31F5A9DE', 'urn:x-cast:com.google.cast.media', { type: 'LOAD_CANCELLED', requestId: cancelled })
    await Promise.all([first, second])
    expect(events.at(-1)).toEqual({ kind: 'playing', state: 'buffering', time: 5 })
  })

  it('talks with Humpback’s receiver', async () => {
    await session.start('31F5A9DE')
    session.say('{"type":"hello"}')
    session.say('x'.repeat(70_000)) // (too long: left out)
    tvs.send('t-31F5A9DE', 'urn:x-cast:com.plekstender.app', '{"type":"hello","games":1}')
    await settle()
    expect(tvs.said).toEqual(['{"type":"hello"}'])
    expect(events).toEqual([{ kind: 'message', text: '{"type":"hello","games":1}' }])
  })

  it('stops the receiver', async () => {
    await session.start('31F5A9DE')
    await session.stop()
    expect(tvs.told.at(-1)).toMatchObject({ type: 'STOP', sessionId: 's-31F5A9DE' })
    expect(events).toEqual([{ kind: 'over', why: 'stopped' }])
  })

  it('ends when something else is started on the TV', async () => {
    await session.start('31F5A9DE')
    tvs.running(0, 'CA5E8412')
    await settle()
    expect(events).toEqual([{ kind: 'over', why: 'ended' }])
  })

  it('ends when the TV goes quiet', async () => {
    await session.start('31F5A9DE')
    await vi.advanceTimersByTimeAsync(30_000)
    expect(events).toEqual([])
    tvs.quiet = true
    await vi.advanceTimersByTimeAsync(25_000)
    expect(events).toEqual([{ kind: 'over', why: 'lost' }])
  })

  it('sends nothing to one that doesn’t prove itself', async () => {
    tvs.proves = false
    const start = expect(session.start('31F5A9DE')).rejects.toThrow('answer')
    tvs.running(1) // (it says it's started: that doesn't count)
    await vi.advanceTimersByTimeAsync(21_000)
    await start
    expect(tvs.asked).toBe(1)
    expect(tvs.told).toEqual([])
    expect(events).toEqual([{ kind: 'over', why: 'lost' }])
  })

  it('nor to one that hangs up', async () => {
    tvs.proves = false
    const start = expect(session.start('31F5A9DE')).rejects.toThrow('hung up')
    tvs.destroy()
    await settle()
    await start
    expect(tvs.told).toEqual([])
  })

  it('gives up on one that doesn’t answer', async () => {
    tvs.answers = false
    const start = expect(session.start('31F5A9DE')).rejects.toThrow('answer')
    await vi.advanceTimersByTimeAsync(21_000)
    await start
    expect(events).toEqual([{ kind: 'over', why: 'lost' }])
  })
})
