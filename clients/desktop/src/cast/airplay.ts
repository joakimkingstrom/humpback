/**
 * AirPlay, on a Mac: Apple's own player and picker (native/airplay.swift), behind the same calls
 * as a Chromecast (session.ts). The picker says where it plays, this Mac or a speaker or a TV:
 * a speaker chosen starts it, and this Mac chosen again (as stopping it) or the speaker gone ends it. The native
 * part doesn't call back, so it's asked how it's going a few times a second while it's in use.
 */
import type { CastEvent, CastTrack } from '../bridge'

/** What AirPlay goes by among the Chromecasts. */
export const AIRPLAY = 'airplay'

/** What airplay.node gives. */
export type AirPlayNative = { send(ask: string, view?: Buffer): void; state(): string }

export type Place = { x: number; y: number; width: number; height: number }

/** How it's going (native/airplay.swift's `state`). */
export type AirPlayState = {
  /** The picker's open, and how many times it's been closed. */
  picking: boolean
  closed: number
  /** The speaker or TV ('': this Mac; none: macOS didn't say). */
  device?: string
  /** The names of all it plays on: one, or a pair's or a group's. */
  names?: string[]
  load: number
  ready: boolean
  failed: boolean
  finished: boolean
  status: 'playing' | 'paused' | 'buffering'
  time: number
}

/** What to call where it plays. A pair or a group goes by a name of macOS's own
 * ("APEndpointAggregate-SM-[0x0135]"), which says nothing: its speakers' names then. */
export function placeName(s: Pick<AirPlayState, 'device' | 'names'>): string {
  const good = [...new Set([...(s.names ?? []), s.device ?? ''])].filter((n) => n.trim() && !/^AP[A-Z]\w*-|\[0x[0-9a-f]+\]/i.test(n))
  const names = s.names?.length ? good.filter((n) => s.names!.includes(n)) : good
  return names.join(' + ') || good[0] || 'AirPlay'
}

const TICK = 200
/** How long after the picker's closed a choice may take to show. */
const CHOICE = 3000
/** "This Mac" for this long: it's over (between two speakers it can say so for a moment). */
const BACK = 800
const ANSWER = 20_000
/** Where it is, told this often as it plays. */
const TELL = 500

export class AirPlay {
  private timer: NodeJS.Timeout | null = null
  /** What's playing through it now: the speaker's name. */
  private name: string | null = null
  private closed = 0
  private lookUntil = 0
  private backSince = 0
  private count = 0
  private loading: { number: number; until: number; done: (ok: boolean) => void } | null = null
  private last = ''
  private toldAt = 0
  private finished = 0

  constructor(
    private readonly native: AirPlayNative,
    private readonly tell: (event: CastEvent) => void,
  ) {}

  private send(ask: object, view?: Buffer) {
    this.native.send(JSON.stringify(ask), view)
  }

  /** Show Apple's picker at this place in the window. */
  pick(view: Buffer, at: Place) {
    this.closed = this.state().closed
    this.send({ do: 'pick', ...at }, view)
    this.lookUntil = Infinity
    this.timer ??= setInterval(() => this.look(), TICK)
  }

  /** Play a track, from `at` seconds. */
  load(track: CastTrack, at: number, autoplay: boolean): Promise<void> {
    this.loading?.done(true) // (Another's been asked for since.)
    const number = ++this.count
    this.last = ''
    this.send({ do: 'load', load: number, url: track.url, type: track.contentType, at, play: autoplay })
    return new Promise((ok, fail) => {
      this.loading = {
        number,
        until: Date.now() + ANSWER,
        done: (worked) => {
          this.loading = null
          if (worked) ok()
          else fail(new Error('It couldn’t be played'))
        },
      }
    })
  }

  play() {
    this.send({ do: 'play' })
  }
  pause() {
    this.send({ do: 'pause' })
  }
  seek(seconds: number) {
    this.send({ do: 'seek', to: seconds })
  }
  volume(level: number, muted: boolean) {
    this.send({ do: 'volume', level, muted })
  }
  /** (There's no receiver of ours on the other end.) */
  say() {}

  /** Play nothing more there. */
  async stop(): Promise<void> {
    this.end('stopped')
  }

  private state(): AirPlayState {
    return JSON.parse(this.native.state()) as AirPlayState
  }

  private look() {
    const s = this.state()
    const now = Date.now()
    if (s.closed !== this.closed) {
      this.closed = s.closed
      this.lookUntil = now + CHOICE
      // (macOS doesn't say where: the picker was used, so take it that something was chosen. Stop
      // in the list ends it.)
      if (s.device === undefined && this.name === null) return this.begin('AirPlay')
    }
    if (s.device && placeName(s) !== this.name) this.begin(placeName(s))
    if (this.name === null) {
      if (!s.picking && now > this.lookUntil) this.rest()
      return
    }
    if (s.device === '' && !s.picking) {
      this.backSince ||= now
      // (Chosen in the picker, or the speaker's gone.)
      if (now - this.backSince >= BACK) return this.end(now < this.lookUntil ? 'stopped' : 'ended')
    } else this.backSince = 0
    this.follow(s, now)
  }

  /** It plays on this speaker now. */
  private begin(name: string) {
    this.name = name
    this.tell({ kind: 'casting', target: { id: AIRPLAY, name, model: 'AirPlay', screen: false } })
  }

  private follow(s: AirPlayState, now: number) {
    if (!s.load || s.load !== this.count) return
    if (this.loading) {
      if (s.failed || now > this.loading.until) return this.loading.done(false)
      if (!s.ready) return
      this.loading.done(true)
    }
    if (s.failed) {
      if (this.last !== 'failed') this.tell({ kind: 'failed' })
      this.last = 'failed'
      return
    }
    if (s.finished) {
      if (this.finished !== s.load) this.tell({ kind: 'finished' })
      this.finished = s.load
      return
    }
    this.finished = 0 // (Sought back after its end.)
    if (s.status === this.last && (s.status !== 'playing' || now - this.toldAt < TELL)) return
    this.last = s.status
    this.toldAt = now
    this.tell({ kind: 'playing', state: s.status, time: s.time })
  }

  private rest() {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  private end(why: 'stopped' | 'ended') {
    this.rest()
    if (this.name === null) return
    this.name = null
    this.backSince = 0
    this.loading?.done(false)
    this.send({ do: 'stop' })
    this.tell({ kind: 'over', why })
  }

  /** Where it plays, as Play lists it (null: not on AirPlay). */
  get device() {
    return this.name === null ? null : { id: AIRPLAY, name: this.name, model: 'AirPlay', screen: false }
  }
}
