/**
 * Casting to one Chromecast, from the app itself: Google's own library only works in Chrome. A
 * line to the device (TLS), over which the app starts a receiver on it, gives it a track to play
 * (a link the Chromecast fetches itself), and hears where it is. The app's part of the protocol
 * is small: connect, a heartbeat, start and stop, load, play, pause, seek, and the volume.
 */
import { connect as tlsConnect } from 'node:tls'
import type { Duplex } from 'node:stream'
import type { CastEvent, CastTrack } from '../bridge'
import type { CastDevice } from './find'
import { AUTH, check, fresh, NotGenuine, question } from './genuine'
import { MOST, packed, reader, type CastMessage } from './message'

const US = 'sender-0'
const DEVICE = 'receiver-0'
const NS = {
  connection: 'urn:x-cast:com.google.cast.tp.connection',
  heartbeat: 'urn:x-cast:com.google.cast.tp.heartbeat',
  receiver: 'urn:x-cast:com.google.cast.receiver',
  media: 'urn:x-cast:com.google.cast.media',
  /** Humpback's own receiver's (frontend/public/cast/receiver.js). */
  ours: 'urn:x-cast:com.plekstender.app',
}

/** How long an answer may take (starting the receiver loads a web page), in ms. */
const ANSWER = 20_000
const BEAT = 5000
/** Nothing heard for this long: the line's gone. */
const SILENCE = 15_000
const TICK = 500

type Json = Record<string, unknown>
const obj = (v: unknown): Json => (v && typeof v === 'object' ? (v as Json) : {})
const list = (v: unknown): Json[] => (Array.isArray(v) ? v.map(obj) : [])

/** The line to a device: its certificate, whatever it is, is what it then has to prove is its own. */
export type Line = Duplex & { getPeerCertificate(): { raw?: Buffer } | null }

/** (Chromecasts sign their own certificates, so there's nothing to check them by here. It's sent
 * nothing until it's proved what it is over this very line: `prove`, genuine.ts.) */
function line(device: CastDevice): Line {
  return tlsConnect({ host: device.address, port: device.port, rejectUnauthorized: false })
}

export class CastSession {
  private stream: Line
  private waiting = new Map<number, { answer: (message: Json) => void; fail: (why: Error) => void }>()
  private request = 0
  private heard = Date.now()
  private timers: NodeJS.Timeout[] = []
  /** The receiver running on it: its session, and who to talk to there. */
  private app: { session: string; transport: string } | null = null
  private starting: { appId: string; ready: (status: Json) => void } | null = null
  /** What it's playing: the time is `time` at `at`, and runs on while it plays. */
  private media: { id: number; state: string; time: number; at: number } | null = null
  /** A track on its way there: what the one before it says no longer counts. */
  private loading = 0
  private over = false
  /** Waiting for its proof: what it answers (the rest it says till then doesn't count). */
  private proof: ((answer: Buffer) => void) | null = null
  private proven = false

  constructor(
    readonly device: CastDevice,
    private readonly tell: (event: CastEvent) => void,
    open: (device: CastDevice) => Line = line,
    private readonly real: typeof check = check,
  ) {
    this.stream = open(device)
    const read = reader((message) => this.hear(message))
    this.stream.on('data', (data: Buffer) => {
      this.heard = Date.now()
      try {
        read(data)
      } catch {
        this.end('lost')
      }
    })
    this.stream.on('error', () => this.end('lost'))
    this.stream.on('close', () => this.end('lost'))
  }

  /** Have it prove it's a real Chromecast. Fails (NotGenuine) if it can't. */
  private async prove(): Promise<void> {
    const nonce = fresh()
    let timer: NodeJS.Timeout | undefined
    try {
      const answer = await new Promise<Buffer>((answered, fail) => {
        if (this.over) return fail(new Error('Not casting'))
        this.proof = answered
        this.stream.once('close', () => fail(new Error('It hung up')))
        timer = setTimeout(() => fail(new Error('It didn’t answer')), ANSWER)
        this.write({ from: US, to: DEVICE, namespace: AUTH, bytes: question(nonce) })
      }).finally(() => {
        clearTimeout(timer)
        this.proof = null
      })
      try {
        this.real(answer, nonce, this.stream.getPeerCertificate()?.raw ?? Buffer.alloc(0))
      } catch (e) {
        throw e instanceof NotGenuine ? e : new NotGenuine('An answer that can’t be read')
      }
      this.proven = true
    } catch (e) {
      this.end('lost')
      throw e
    }
  }

  /** Start this receiver on it, once it's proved what it is. Fails if it doesn't answer, or can't. */
  async start(appId: string): Promise<void> {
    await this.prove()
    this.send(DEVICE, NS.connection, { type: 'CONNECT', origin: {} })
    this.timers.push(
      setInterval(() => {
        if (Date.now() - this.heard > SILENCE) return this.end('lost')
        this.send(DEVICE, NS.heartbeat, { type: 'PING' })
      }, BEAT),
      setInterval(() => this.now(), TICK),
    )
    try {
      const answer = await new Promise<Json>((ready, fail) => {
        this.starting = { appId, ready }
        this.ask(DEVICE, NS.receiver, { type: 'LAUNCH', appId }).then(ready, fail)
      }).finally(() => (this.starting = null))
      const app = list(obj(answer.status).applications).find((a) => a.appId === appId)
      if (!app || typeof app.sessionId !== 'string' || typeof app.transportId !== 'string') throw new Error('It didn’t start')
      this.app = { session: app.sessionId, transport: app.transportId }
      this.send(app.transportId, NS.connection, { type: 'CONNECT', origin: {} })
    } catch (e) {
      this.end('lost')
      throw e
    }
  }

  /** Play a track, from `at` seconds. */
  async load(track: CastTrack, at: number, autoplay: boolean): Promise<void> {
    if (!this.app) throw new Error('Not casting')
    const turn = (this.loading = ++this.request)
    this.media = null
    const asked = this.ask(this.app.transport, NS.media, {
      type: 'LOAD',
      sessionId: this.app.session,
      media: {
        contentId: track.url,
        contentType: track.contentType,
        streamType: 'BUFFERED',
        metadata: {
          metadataType: 3, // (a music track)
          title: track.title,
          artist: track.artist,
          albumName: track.album,
          images: track.cover ? [{ url: track.cover }] : [],
        },
        customData: { itemKey: track.itemKey },
      },
      currentTime: at,
      autoplay,
    })
    try {
      const answer = await asked
      if (turn !== this.loading) return // (Another's been asked for since.)
      this.loading = 0
      this.status(answer)
    } catch (e) {
      if (turn !== this.loading) return // (It drops the one before, and says so.)
      this.loading = 0
      throw e
    }
  }

  play() {
    this.control({ type: 'PLAY' })
  }
  pause() {
    this.control({ type: 'PAUSE' })
  }
  seek(seconds: number) {
    this.control({ type: 'SEEK', currentTime: seconds })
  }

  /** The device's volume, 0 to 1. */
  volume(level: number, muted: boolean) {
    for (const volume of [{ level }, { muted }]) this.send(DEVICE, NS.receiver, { type: 'SET_VOLUME', requestId: ++this.request, volume })
  }

  /** Something for Humpback's own receiver. */
  say(message: string) {
    // (One that's too long for the protocol isn't sent, as in Chrome.)
    if (this.app && Buffer.byteLength(message) < MOST - 1000)
      this.write({ from: US, to: this.app.transport, namespace: NS.ours, text: message })
  }

  /** Stop the receiver, and hang up: done once it's been told. */
  stop(): Promise<void> {
    const told = new Promise<void>((done) => this.stream.once('finish', done).once('close', done))
    if (this.app) this.send(DEVICE, NS.receiver, { type: 'STOP', requestId: ++this.request, sessionId: this.app.session })
    this.end('stopped')
    return told
  }

  private control(message: Json) {
    if (!this.app || !this.media) return
    this.send(this.app.transport, NS.media, { ...message, requestId: ++this.request, mediaSessionId: this.media.id })
  }

  private write(message: CastMessage) {
    if (!this.over && !this.stream.destroyed) this.stream.write(packed(message))
  }

  private send(to: string, namespace: string, message: Json) {
    this.write({ from: US, to, namespace, text: JSON.stringify(message) })
  }

  /** Send it, and wait for its answer (told by its number). */
  private ask(to: string, namespace: string, message: Json): Promise<Json> {
    const requestId = ++this.request
    return new Promise<Json>((answer, fail) => {
      if (this.over) return fail(new Error('Not casting'))
      const timer = setTimeout(() => this.waiting.get(requestId)?.fail(new Error('It didn’t answer')), ANSWER)
      const done =
        <T>(then: (value: T) => void) =>
        (value: T) => {
          clearTimeout(timer)
          this.waiting.delete(requestId)
          then(value)
        }
      this.waiting.set(requestId, { answer: done(answer), fail: done(fail) })
      this.send(to, namespace, { ...message, requestId })
    })
  }

  private hear({ from, namespace, text, bytes }: CastMessage) {
    if (namespace === AUTH && bytes && from === DEVICE) return this.proof?.(bytes)
    if (!this.proven || text === undefined) return
    if (namespace === NS.ours) {
      if (this.app?.transport === from) this.tell({ kind: 'message', text })
      return
    }
    let message: Json
    try {
      message = obj(JSON.parse(text))
    } catch {
      return
    }
    if (message.type === 'PING') return this.send(from, NS.heartbeat, { type: 'PONG' })
    if (message.type === 'CLOSE' && (from === DEVICE || from === this.app?.transport)) return this.end('ended')
    const asked = typeof message.requestId === 'number' ? this.waiting.get(message.requestId) : undefined
    if (/_(ERROR|FAILED|CANCELLED)$|^INVALID_/.test(String(message.type))) return asked?.fail(new Error(String(message.type)))
    if (message.type === 'RECEIVER_STATUS') {
      // (Something else was started on it, or it was stopped from another device.)
      const apps = list(obj(message.status).applications)
      if (this.app && !apps.some((a) => a.sessionId === this.app!.session)) return this.end('ended')
      // (While it starts, it also tells what it was doing before: only the receiver itself counts.)
      if (this.starting) {
        if (apps.some((a) => a.appId === this.starting!.appId && a.transportId)) this.starting.ready(message)
        return
      }
    }
    if (asked) return asked.answer(message)
    if (message.type === 'MEDIA_STATUS' && from === this.app?.transport && !this.loading) this.status(message)
  }

  private status(message: Json) {
    const s = list(message.status)[0]
    if (!s || typeof s.mediaSessionId !== 'number') return
    // (One about a track that's been replaced.)
    if (this.media && s.mediaSessionId < this.media.id) return
    const was = this.media
    const state = String(s.playerState ?? was?.state ?? 'IDLE')
    const time = typeof s.currentTime === 'number' ? s.currentTime : this.time()
    this.media = { id: s.mediaSessionId, state, time, at: Date.now() }
    if (state !== 'IDLE') return this.now(true)
    this.media = null
    if (s.idleReason === 'FINISHED') this.tell({ kind: 'finished' })
    else if (s.idleReason === 'ERROR') this.tell({ kind: 'failed' })
  }

  private time(): number {
    const m = this.media
    return m ? m.time + (m.state === 'PLAYING' ? (Date.now() - m.at) / 1000 : 0) : 0
  }

  /** Tell where it is: as it changes, and as it plays. */
  private now(changed = false) {
    const m = this.media
    if (!m || (!changed && m.state !== 'PLAYING')) return
    const state = m.state === 'PLAYING' ? 'playing' : m.state === 'PAUSED' ? 'paused' : 'buffering'
    this.tell({ kind: 'playing', state, time: this.time() })
  }

  /** It's over, however it came to be (told once). */
  private end(why: 'stopped' | 'ended' | 'lost') {
    if (this.over) return
    this.over = true
    for (const timer of this.timers) clearInterval(timer)
    for (const { fail } of [...this.waiting.values()]) fail(new Error('It hung up'))
    this.stream.end()
    // (A line that won't close by itself.)
    setTimeout(() => this.stream.destroy(), 1000).unref()
    this.tell({ kind: 'over', why })
  }
}
