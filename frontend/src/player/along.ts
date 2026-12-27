import { openOnAirLine, onAirStream, type OnAir } from '../api/broadcasts'
import { retryAfter, splitEvents } from './events'
import { fadeIn, fadeOut } from './fades'

/**
 * Listening along to a broadcast (the page at /live/{token}): its line to the server, which
 * says what's on, and the player that follows it. The page plays each track itself, from
 * where the broadcaster is: about a second apart, not in step. It's only moved when it's more
 * than a few seconds out, as moving is heard; and a track that has ended goes on to the next
 * at once, loaded ahead, without waiting to be told. The broadcaster's player says ahead where
 * in a track the next one will start and how the two fade (`handover`), and the same is done
 * here at the same place.
 */

// --- the line ---------------------------------------------------------------------------------

const SHORTEST_MS = 5_000 // a line closed sooner than this counts as failing
const SILENT_MS = 45_000 // (something comes down it every 20 s: silent this long, it's dead)

type Handover = NonNullable<OnAir['handover']>

export type Said =
  | { kind: 'hello'; listener: string }
  | { kind: 'full'; most: number }
  | { kind: 'now'; now: OnAir }
  | { kind: 'over' }
  /** The line can't be opened (and is tried again). */
  | { kind: 'lost' }

/** Keep a line open until the broadcast is over, or `signal` says stop. */
export async function followBroadcast(token: string, say: (said: Said) => void, signal: AbortSignal): Promise<void> {
  let me: string | null = null
  let failures = 0
  while (!signal.aborted) {
    const opened = Date.now()
    const line = new AbortController()
    const stop = () => line.abort()
    signal.addEventListener('abort', stop)
    let silent = setTimeout(stop, SILENT_MS)
    try {
      const answer = await openOnAirLine(token, me, line.signal)
      if (answer.status === 404) return say({ kind: 'over' })
      if (!answer.ok || !answer.body) throw new Error(`The line wasn't opened (${answer.status}).`)
      const reader = answer.body.getReader()
      const text = new TextDecoder()
      let rest = ''
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        clearTimeout(silent)
        silent = setTimeout(stop, SILENT_MS)
        const read = splitEvents(rest + text.decode(value, { stream: true }))
        rest = read.rest
        for (const { event, data } of read.events) {
          if (event === 'over') return say({ kind: 'over' })
          if (event === 'hello') {
            me = (JSON.parse(data) as { listener: string }).listener
            say({ kind: 'hello', listener: me })
          } else if (event === 'full') say({ kind: 'full', most: (JSON.parse(data) as { most: number }).most })
          else if (event === 'now') say({ kind: 'now', now: JSON.parse(data) as OnAir })
        }
      }
      failures = Date.now() - opened < SHORTEST_MS ? failures + 1 : 0
    } catch {
      if (signal.aborted) return
      failures = Date.now() - opened < SHORTEST_MS ? failures + 1 : 1
      if (failures > 1) say({ kind: 'lost' })
    } finally {
      clearTimeout(silent)
      signal.removeEventListener('abort', stop)
    }
    await new Promise<void>((go) => {
      const timer = setTimeout(go, retryAfter(failures))
      signal.addEventListener('abort', () => (clearTimeout(timer), go()), { once: true })
    })
  }
}

// --- what to do -------------------------------------------------------------------------------

const OUT_S = 3 // moved when it's further out than this
const ENDING_S = 3 // a track this near its end is let finish
const NEAR_END_S = 6 // the broadcaster this near a track's end: the next may have begun here

/** What the listener's player is on: which item, where, how long it is, whether it has ended. */
export type Doing = { item: number; at: number; length: number; ended: boolean } | null

/** What to do now, with the broadcaster at `place` (seconds): nothing (`stay`), go to their
 * place in this track (`move`), play their track (`change`), or be quiet. */
export function whatNow(now: OnAir | null, place: number, doing: Doing): 'stay' | 'move' | 'change' | 'quiet' {
  if (!now?.track || now.state !== 'playing' || !now.track.playable) return 'quiet'
  if (!doing) return 'change'
  const length = (now.track.duration_ms ?? 0) / 1000 || Infinity
  if (doing.item === now.track.id) {
    // (Ended here a moment before it does there: wait for what's next.)
    if (doing.ended) return place < length - NEAR_END_S ? 'move' : 'stay'
    return Math.abs(doing.at - place) > OUT_S ? 'move' : 'stay'
  }
  // The next one began here a moment before it did there, or there it isn't shown yet.
  const starts = Math.min(length - NEAR_END_S, (now.handover?.at_ms ?? Infinity) / 1000 - OUT_S)
  if (doing.item === now.next_id && place > starts) return 'stay'
  // A moment behind: the end of the last one is let finish.
  if (!doing.ended && place < ENDING_S * 2 && doing.length - doing.at < ENDING_S) return 'stay'
  return 'change'
}

const PLAYS_OUT_S = 15 // a track with this much left is let play out under the next one
const SKIP_S = 1.2 // the fade when the broadcaster skips

/** Two tracks overlapping, in seconds from when the next one starts: the last goes out over
 * `out` from `outAfter`, and the next is silent until `inAfter` and comes in over `in`. */
type Fade = { out: number; in: number; outAfter?: number; inAfter?: number }

/** How the broadcaster's player said a track gives way to the next, with `left` of it still to
 * play here. */
export function asPlanned(plan: Handover, left: number): Fade | null {
  if (!(left > 0.05)) return null
  // (With no fade it plays to its end, which stops it: a little longer than it needs.)
  const going = plan.out_after_ms == null ? { outAfter: left + 1, out: 0 } : { outAfter: plan.out_after_ms / 1000, out: plan.out_ms / 1000 }
  return { ...going, inAfter: plan.in_after_ms / 1000, in: plan.in_ms / 1000 }
}

/** A fade's level at `s`, starting at `after` and taking `over`: `shape` gives it its curve. */
const levelAt = (s: number, after: number, over: number, shape: (p: number) => number) =>
  s < after ? shape(0) : over > 0 ? shape((s - after) / over) : shape(1)

/** How a track gives way to the next when that wasn't said, with `left` of it still to play. The
 * broadcaster's player says the next is on once it's the louder of the two, with the end of the
 * last still sounding: so that end is heard here too, going down. Further from its end, it was
 * skipped: a short fade. `volume`: whether a page can set it (on an iPhone it can't: there an
 * ending plays out as it is, which is quiet by itself, and a skip is a cut). `skip`: how
 * long the broadcaster's own took. */
export function givesWay(left: number, volume: boolean, skip = { out: SKIP_S, in: SKIP_S }): Fade | null {
  if (!(left > 0.05)) return null
  if (left <= PLAYS_OUT_S) return { out: left, in: Math.min(SKIP_S, left) }
  return volume ? { out: Math.min(skip.out, left), in: skip.in } : null
}

// --- the player -------------------------------------------------------------------------------

const LOOK_MS = 5_000
const MOVE_AGAIN_MS = 15_000 // (moving means loading again: not over and over on a slow line)
const AHEAD_S = 45 // the next track is loaded when this much is left
const TRY_AGAIN_MS = 20_000
// (A moment of silence: played on the click, so that a phone lets both players start later.)
const SILENCE = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEARKwAAIhYAQACABAAZGF0YQAAAAA='

type Deck = {
  el: HTMLAudioElement
  item: number | null
  listener: string
  quality: OnAir['quality']
  converted: boolean
  failed: number
  /** Its fade, 0 to 1, under the volume. */
  gain: number
}

/** Whether a page can set how loud it plays (an iPhone or iPad leaves that to its buttons). */
function setsVolume(el: HTMLAudioElement): boolean {
  const was = el.volume
  el.volume = 0.5
  const can = el.volume === 0.5
  el.volume = was
  return can
}

export class Along {
  listening = false
  /** It can't be played (the track, or this browser). */
  problem = false
  volume = 1
  muted = false
  /** Whether tracks can fade here (givesWay). */
  readonly fades: boolean
  private now: OnAir | null = null
  private heard = 0
  private me: string | null = null
  private decks: Deck[]
  private moved = 0
  private timer: ReturnType<typeof setInterval> | undefined
  /** Two tracks overlapping: `from` is on its way out. */
  private fading: { from: Deck; timer: ReturnType<typeof setInterval> } | null = null
  /** How tracks give way to the next, as last said, by track: the one on there, and the one
   * still playing here, which may be the one before. */
  private planned = new Map<number, Handover>()
  /** The next track's start, timed closely as it nears. */
  private turn: ReturnType<typeof setTimeout> | undefined

  private token: string
  private changed: () => void

  constructor(token: string, changed: () => void, make: () => HTMLAudioElement = () => new Audio()) {
    this.token = token
    this.changed = changed
    this.decks = [0, 1].map(() => ({
      el: make(),
      item: null,
      listener: '',
      quality: 'original' as const,
      converted: false,
      failed: 0,
      gain: 1,
    }))
    this.fades = setsVolume(this.decks[0].el)
    for (const deck of this.decks) {
      deck.el.preload = 'auto'
      deck.el.addEventListener('ended', () => {
        if (deck === this.fading?.from) this.faded()
        else if (deck === this.decks[0]) this.ended()
      })
      deck.el.addEventListener('error', () => this.failed(deck))
      deck.el.addEventListener('timeupdate', () => this.watch(deck))
      deck.el.addEventListener('playing', () => deck === this.decks[0] && this.changed())
    }
  }

  /** Who this listener is (tracks are asked for as them). */
  hello(listener: string) {
    this.me = listener
  }

  /** What's on, as the line said it. */
  hear(now: OnAir) {
    this.now = now
    this.heard = Date.now()
    for (const track of this.planned.keys()) if (track === now.track?.id || track !== this.decks[0].item) this.planned.delete(track)
    if (now.track && now.handover) this.planned.set(now.track.id, now.handover)
    this.moved = 0 // (Said because something changed: it may move at once.)
    this.follow()
  }

  /** Where the broadcaster is in their track, in seconds. */
  place(): number {
    if (!this.now?.track) return 0
    const at = this.now.position_ms / 1000 + (this.now.state === 'playing' ? (Date.now() - this.heard) / 1000 : 0)
    return Math.min(at, (this.now.track.duration_ms ?? Infinity) / 1000)
  }

  /** Where the track shown is here: what's heard, when it's playing here; else the
   * broadcaster's place. */
  position(): number {
    const [on] = this.decks
    return this.listening && on.item === this.now?.track?.id && !on.el.paused ? on.el.currentTime : this.place()
  }

  /** (On a click: a browser only lets sound start then.) */
  listen() {
    this.listening = true
    this.problem = false
    for (const deck of this.decks) {
      deck.item = null
      deck.failed = 0
      deck.el.src = SILENCE
      void deck.el.play()?.catch(() => undefined)
    }
    this.moved = 0
    clearInterval(this.timer)
    this.timer = setInterval(() => this.follow(), LOOK_MS)
    this.follow()
    this.changed()
  }

  stop() {
    this.listening = false
    clearInterval(this.timer)
    clearTimeout(this.turn)
    this.faded()
    for (const deck of this.decks) this.empty(deck)
    this.changed()
  }

  setVolume(volume: number, muted = false) {
    this.volume = volume
    this.muted = muted
    for (const deck of this.decks) this.loudness(deck)
    this.changed()
  }

  private loudness({ el, gain }: Deck) {
    el.volume = this.volume * gain
    // (Where the volume can't be set, a track that's to be silent still can be.)
    el.muted = this.muted || (!this.fades && gain === 0)
  }

  /** The last track goes out under the next, `late` seconds into it. */
  private fade(from: Deck, to: Deck, { out, in: into, outAfter = 0, inAfter = 0 }: Fade, late = 0) {
    const began = Date.now() - late * 1000
    const step = () => {
      const s = (Date.now() - began) / 1000
      from.gain = levelAt(s, outAfter, out, fadeOut)
      to.gain = levelAt(s, inAfter, this.fades ? into : 0, fadeIn)
      this.loudness(from)
      this.loudness(to)
      if (s >= Math.max(outAfter + out, inAfter + into)) this.faded()
    }
    this.fading = { from, timer: setInterval(step, 50) }
    step()
  }

  /** The fade is over (or cut short): the last track stops, and the next is at its full level. */
  private faded() {
    if (!this.fading) return
    const { from, timer } = this.fading
    this.fading = null
    clearInterval(timer)
    this.empty(from)
    for (const deck of this.decks) {
      deck.gain = 1
      this.loudness(deck)
    }
  }

  private empty(deck: Deck) {
    deck.el.pause()
    deck.item = null
    deck.el.removeAttribute('src')
    deck.el.load()
  }

  private load(deck: Deck, item: number, converted = false) {
    deck.item = item
    deck.listener = this.me ?? ''
    deck.quality = this.now?.quality ?? 'original'
    deck.converted = converted
    deck.gain = 1
    this.loudness(deck)
    deck.el.src = onAirStream(this.token, item, deck.listener, deck.quality, converted)
  }

  /** Go to a place in what's loaded, once it's known how long it is (`exact`: also one near
   * its start, such as after talk there). */
  private goTo(deck: Deck, place: () => number, exact = false) {
    const { el, item } = deck
    const go = () => {
      if (deck.item !== item) return
      const to = place()
      // (From the start when they've only just begun: nothing's missed for a second.)
      if (exact || to > 1.5 || el.currentTime > 1.5) el.currentTime = to
    }
    if (el.readyState >= 1) go()
    else el.addEventListener('loadedmetadata', go, { once: true })
  }

  private play(deck: Deck) {
    const { el } = deck
    void el.play()?.catch((e: unknown) => {
      // (The browser wants another click first.)
      if ((e as Error)?.name === 'NotAllowedError' && this.decks[0] === deck) this.stop()
    })
  }

  /** The next deck takes over with this item, from `place`. */
  private change(item: number, place: () => number, exact = false) {
    this.faded()
    const [before, after] = this.decks
    const { el } = before
    clearTimeout(this.turn)
    let over: Fade | null = null
    let late = 0
    if (before.item !== null && !el.paused && !el.ended) {
      const left = el.duration - el.currentTime
      const said = this.planned.get(before.item)
      const plan = said?.item_id === item ? said : null
      const past = plan ? el.currentTime - plan.at_ms / 1000 : -Infinity
      const skipped = this.now?.track?.id === item ? this.now.skipped : null
      if (plan && past > -OUT_S) {
        over = asPlanned(plan, left)
        late = Math.max(0, past)
      } else if (skipped) over = givesWay(left, this.fades, { out: skipped.out_ms / 1000, in: skipped.in_ms / 1000 })
      else over = givesWay(left, this.fades)
    }
    if (after.item !== item) this.load(after, item)
    this.decks = [after, before]
    this.problem = false
    this.goTo(after, place, exact)
    this.play(after)
    if (over) this.fade(before, after, over, late)
    else this.empty(before)
    this.changed()
  }

  /** The next track starts where the broadcaster's player said it will, in the one playing. */
  private watch(deck: Deck) {
    const { el, item } = deck
    const plan = this.now?.handover
    if (!plan || !this.listening || this.now?.state !== 'playing' || this.fading) return
    if (deck !== this.decks[0] || item !== this.now.track?.id || plan.item_id !== this.now.next_id || el.paused) return
    const left = plan.at_ms / 1000 - el.currentTime
    if (left > 0.5) return
    clearTimeout(this.turn)
    if (left > 0.02) {
      this.turn = setTimeout(() => this.watch(deck), left * 1000)
      return
    }
    this.next(plan.item_id, Math.max(0, -left))
  }

  /** On to the next track before the broadcaster says it's on, `late` seconds after its start. */
  private next(item: number, late = 0) {
    const from = (this.now?.handover?.from_ms ?? 0) / 1000
    this.change(item, () => from + late, from > 0)
  }

  private ended() {
    const now = this.now
    const [on] = this.decks
    if (this.listening && now?.state === 'playing' && now.next_id !== null && now.next_id !== undefined && on.item === now.track?.id) {
      if (this.place() > (now.track?.duration_ms ?? 0) / 1000 - NEAR_END_S) return this.next(now.next_id)
    }
    this.follow()
  }

  private failed(deck: Deck) {
    if (deck.item === null || !this.listening) return
    const on = deck === this.decks[0]
    const again = (converted: boolean) => {
      this.load(deck, deck.item!, converted)
      if (!on) return
      this.goTo(deck, () => this.place())
      this.play(deck)
    }
    // (Asked for as who this was before the line opened again, or in the quality before it
    // was changed: that can't be carried on with.)
    const { quality } = this.now ?? deck
    if (this.me && (deck.listener !== this.me || deck.quality !== quality)) return again(deck.converted)
    // The browser can't play the file as it is: converted, then.
    if (!deck.converted) return again(true)
    deck.failed = Date.now()
    if (on) {
      this.problem = true
      this.changed()
    } else deck.item = null
  }

  /** How long until the next track starts (seconds). */
  private until(el: HTMLAudioElement): number {
    return Math.min(el.duration, (this.now?.handover?.at_ms ?? Infinity) / 1000) - el.currentTime
  }

  /** Bring what's heard here in line with what's on. */
  private follow() {
    if (!this.listening || !this.me) return
    const now = this.now
    const [on, after] = this.decks
    const { el } = on
    const doing: Doing = on.item === null ? null : { item: on.item, at: el.currentTime, length: el.duration || Infinity, ended: el.ended }
    const todo = whatNow(now, this.place(), doing)
    if (todo === 'quiet') {
      this.faded()
      if (on.item !== null) el.pause()
      return
    }
    const track = now!.track!
    if (this.problem && on.item === track.id) {
      if (Date.now() - on.failed < TRY_AGAIN_MS) return
      this.problem = false
      this.load(on, track.id)
      this.goTo(on, () => this.place())
      this.play(on)
      return
    }
    if (todo === 'change') return this.change(track.id, () => this.place())
    // (Still loading, or just moved: it's given time.)
    if (todo === 'move' && el.readyState >= 1 && Date.now() - this.moved > MOVE_AGAIN_MS) {
      this.moved = Date.now()
      this.goTo(on, () => this.place())
    }
    if (el.paused && !el.ended) this.play(on)
    const next = now!.next_id ?? null
    if (next !== null && !this.fading && after.item !== next && on.item === track.id && this.until(el) < AHEAD_S) this.load(after, next)
    this.watch(on)
  }
}
