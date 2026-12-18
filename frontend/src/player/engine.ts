import { useSyncExternalStore } from 'react'
import { ApiError, errorMessage } from '../api/client'
import { imageUrl } from '../api/library'
import {
  addToQueue,
  createQueue,
  fetchAlbumNeighbour,
  fetchMoar,
  fetchQueue,
  fetchRamps,
  moveInQueue,
  removeFromQueue,
  sendTimeline,
  shuffleQueue,
  airplayBase,
  streamUrl,
  type Queue,
  type QueueItem,
  type QueueSource,
} from '../api/player'
import { onPreviewPlay, stopAudio } from '../audio'
import { log, named, secs } from './devLog'
import {
  fadeIn,
  fadeOut,
  fadePlan,
  gapless,
  handoverAfter,
  quietSpan,
  skipFade,
  type FadeOptions,
  type FadePlan,
  type Press,
} from './fades'
import { isLossless, targetFor, type Target } from './quality'
import { BANDS, boost, currentEqualiser, watchEqualiser, type Equaliser } from './equaliser'
import { asAlbum, gainOf, NO_LEVELLING, trackDb, type Levelling } from './loudness'
import { NO_DIALS } from '../dials'
import { guestDjOf, NO_ANALYSIS_NOTE, playsAlong, usesSound } from './stations'
import { fetchGuestDj, fetchRadioNext, specOf, type GuestDj, type StationRules, type StationSpec } from '../api/radio'

/**
 * The player's engine: a plain module, made once, outside React, so navigating, re-rendering
 * or switching modes never touches the music. React reads it through `usePlayer()`.
 *
 * Two audio elements ("decks"): one plays while the other has the next song loaded, and they
 * hand over when a song ends, so there's next to no gap. The queue is the server's (it keeps
 * it); the engine holds the part around the playing song and reads more as it goes. The
 * server is told what's playing (timelines, which is where plays are counted), and the queue
 * and the place in it are remembered, so a reload comes back where it was (paused).
 */

export type Repeat = 'off' | 'all' | 'one'
export type Status = 'idle' | 'loading' | 'playing' | 'paused'

export type PlayerState = {
  libraryId: number | null
  queueId: number | null
  version: number
  /** Part of the queue, in order, around the playing song. */
  items: QueueItem[]
  /** The playing song's place in `items` (-1: nothing). */
  index: number
  total: number
  shuffled: boolean
  repeat: Repeat
  status: Status
  /** Seconds into the song, and its length. */
  position: number
  duration: number
  volume: number
  muted: boolean
  /** What's playing, in words ("Paranoid Android · OK Computer"), for the queue's header. */
  label: string | null
  error: string | null
  /** A station of Humpback's playing (its dials can be turned while it plays). */
  station: PlayingStation | null
  /** A radio playing, Humpback's station or one of Plex's: no shuffling it, and repeating
   * is just this track (there's no "all" to go round). */
  radio: boolean
  /** Queue items a DJ put in (a station's, or the one on what's playing; marked in the queue). */
  dj: number[]
  /** The DJ on what's playing (not a station: it has its own), kept in this browser; null:
   * none. Its tracks go in after each of yours as it starts. */
  guestDj: GuestDj | null
  /** A passing word ("MOAR! … plays next"), gone after a few seconds. */
  note: string | null
  /** What can be done about it ("Undo"), while it shows. */
  noteAction: { label: string; run: () => void } | null
  /** The queue items MOAR! added (marked in the queue). */
  moar: number[]
  /** Where the bridge DJ had nothing to add because two of yours already sound close enough:
   * a thin line between them in the queue, so it's seen to have worked. */
  close: CloseEnough[]
  /** What's playing was started by autoplay (not by you). */
  autoplayed: boolean
  /** What played before what's playing was started (its label): `goBack` puts it back. */
  previous: { label: string | null } | null
}

/** Two queue items the bridge found close enough to need nothing between them. */
export type CloseEnough = { after: number; next: number }

/** The items a "close enough" line goes before: the `next` of each, while the one before it
 * (MOAR!'s aside) is still its `after`, so a line whose two have been moved apart goes. */
export function closeEnoughBefore(items: QueueItem[], close: CloseEnough[], moar: number[]): Set<number> {
  const out = new Set<number>()
  for (const { after, next } of close) {
    const at = items.findIndex((x) => x.item_id === next)
    const before = items.slice(0, Math.max(at, 0)).filter((x) => !moar.includes(x.item_id))
    if (at > 0 && before[before.length - 1]?.item_id === after) out.add(next)
  }
  return out
}

export type PlayingStation = { id: number | null; name: string; spec: StationSpec; rules: StationRules; startedAt: number }

const STORE_KEY = 'humpback-player'
const TIMELINE_EVERY_MS = 15_000
const PRELOAD_LEFT_S = 30
const WINDOW = 30

type Saved = {
  libraryId: number
  queueId: number
  itemId: number
  position: number
  volume: number
  muted: boolean
  repeat: Repeat
  label: string | null
  source: QueueSource | null
  station?: PlayingStation | null
  radio?: { played: number[]; ids: number[] }
}

const SOURCES: string[] = ['songs', 'album', 'playlist', 'artist']
function loadSaved(): Partial<Saved> {
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) ?? '{}') as Partial<Saved>
    // (One of Plex's radios or mixes, from before they went: its tracks play, it can't start again.)
    if (saved.source && !SOURCES.includes(saved.source.kind)) saved.source = null
    return saved
  } catch {
    return {}
  }
}

const saved = loadSaved()

const GUEST_DJ_KEY = 'humpback-guest-dj'
function loadGuestDj(): GuestDj | null {
  try {
    return guestDjOf(localStorage.getItem(GUEST_DJ_KEY))
  } catch {
    return null
  }
}

let state: PlayerState = {
  libraryId: null,
  queueId: null,
  version: 1,
  items: [],
  index: -1,
  total: 0,
  shuffled: false,
  repeat: saved.repeat ?? 'off',
  status: 'idle',
  position: 0,
  duration: 0,
  volume: saved.volume ?? 0.8,
  muted: saved.muted ?? false,
  label: null,
  error: null,
  station: null,
  radio: false,
  dj: [],
  guestDj: loadGuestDj(),
  note: null,
  noteAction: null,
  moar: [],
  close: [],
  autoplayed: false,
  previous: null,
}
let source: QueueSource | null = saved.source ?? null
// A station: the songs it has queued (its history, to go on from) and their items (the ones a
// turn of a dial can replace).
let radioPlayed: number[] = saved.radio?.played ?? []
let radioIds: number[] = saved.radio?.ids ?? []
const AHEAD = 10 // songs a station keeps ahead (the queue shows twelve)
const listeners = new Set<() => void>()

function set(next: Partial<PlayerState>) {
  state = { ...state, ...next }
  listeners.forEach((l) => l())
}

export function getPlayerState(): PlayerState {
  return state
}

export function subscribePlayer(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The player's state, for React. */
export function usePlayer(): PlayerState {
  return useSyncExternalStore(subscribePlayer, getPlayerState, getPlayerState)
}

/** A track was rated (its stars in the bar or now playing): the queue's copy follows. */
export function setItemRating(itemKey: number, rating: number | null) {
  if (!state.items.some((x) => x.item_key === itemKey)) return
  set({ items: state.items.map((x) => (x.item_key === itemKey ? { ...x, user_rating: rating } : x)) })
}

export function current(): QueueItem | null {
  return state.items[state.index] ?? null
}

// --- the decks ----------------------------------------------------------------------------

// `gain` is the deck's fade (0 to 1), under the volume.
/** `item`: the track last loaded on it (what it plays while it's still `itemId`). */
type Deck = { el: HTMLAudioElement; itemId: number | null; gain: number; item?: QueueItem }
let decks: [Deck, Deck] | null = null
let live = 0 // which deck is playing

function makeDeck(): Deck {
  const el = new Audio()
  el.preload = 'auto'
  // A track a paired server shares is played straight from that server, another site to this
  // page: asked for this way, its sound may go through the fades and the equaliser like ours.
  el.crossOrigin = 'anonymous'
  el.setAttribute('x-webkit-airplay', 'allow') // (Safari: it can go to AirPlay)
  return { el, itemId: null, gain: 1 }
}

/** On one deck only: AirPlay (Safari) takes one audio element, so while it's on every song
 * plays on that one (no gapless or fades between songs). */
let oneDeck = false
export function setOneDeck(on: boolean) {
  oneDeck = on
  if (on && decks) {
    const other = spare()
    if (other.el.paused) release(other)
  }
}

/** The decks' audio elements (made if they aren't yet), and the one playing. */
export function deckElements(): HTMLAudioElement[] {
  return getDecks().map((d) => d.el)
}
export function playingElement(): HTMLAudioElement {
  return playing().el
}

function getDecks(): [Deck, Deck] {
  if (!decks) {
    decks = [makeDeck(), makeDeck()]
    decks.forEach((deck, n) => wire(deck, n))
    applyVolume()
  }
  return decks
}

function playing(): Deck {
  return getDecks()[live]
}

function spare(): Deck {
  return getDecks()[1 - live]
}

function wire(deck: Deck, n: number) {
  const el = deck.el
  const mine = () => n === live
  el.addEventListener('timeupdate', () => {
    if (handover && Date.now() >= handover.at) settleHandover()
    if (!mine()) return
    set({ position: el.currentTime })
    if (Number.isFinite(el.duration) && el.duration - el.currentTime < preloadLead()) preloadNext()
    maybeFade(el)
    positionToMediaSession()
  })
  el.addEventListener('durationchange', () => {
    if (mine() && Number.isFinite(el.duration)) set({ duration: el.duration })
  })
  el.addEventListener('playing', () => {
    // (The Web Audio chain, made before anything was clicked, waits to be let go: as soon as
    // something plays, or nothing's heard.)
    wakeChain()
    if (!mine()) return
    clearTimeout(stuckTimer)
    pausedSince = null
    failures = 0
    set({ status: 'playing' })
    timeline('playing')
  })
  el.addEventListener('waiting', () => {
    if (!mine()) return
    if (state.status === 'playing') timeline('buffering')
    watchStuck(deck)
  })
  el.addEventListener('stalled', () => {
    if (mine() && !el.paused) watchStuck(deck)
  })
  el.addEventListener('pause', () => {
    if (ownPause && mine()) {
      ownPause = false
      return
    }
    if (!mine() || el.ended) return
    clearTimeout(stuckTimer)
    pausedSince = Date.now()
    set({ status: 'paused' })
    timeline('paused')
    remember()
  })
  el.addEventListener('ended', () => {
    // (A track ending while the next one plays, before that's shown: the next is shown now.)
    if (handover?.from === deck) settleHandover()
    if (mine()) void songEnded()
    else if (deck.itemId !== null) release(deck) // (the outgoing track, played out)
  })
  el.addEventListener('error', () => {
    if (deck.itemId === null) return
    if (mine()) void cantPlay()
    else deck.itemId = null // (the song loaded ahead failed: it's loaded again when it's its turn)
  })
}

/** Where the playing song is, right now (smoother than the state's position: karaoke's words
 * fill by it). Casting: the TV's last word, and the time since. */
export function playingTime(): number {
  if (remote) return heard.t + (state.status === 'playing' ? (performance.now() - heard.at) / 1000 : 0)
  return decks ? playing().el.currentTime : state.position
}

// --- the sound on its way out: levelling, downmixing, karaoke's voice -------------------------

// One Web Audio chain for both decks, made the first time something needs it (and kept: an
// element given to Web Audio stays there). Each deck: its level (the track's gain, from
// loudness levelling and DSD gain) into the limiter, and beside it karaoke's voice cut (the
// middle of the stereo, the bass and very top kept: 0 unless it's on). Then the limiter (Web
// Audio's is stereo, so through the chain everything is) and the output, in stereo when
// downmixing. Safari doesn't get it for levelling: an element in Web Audio may not reach
// AirPlay, so there levelling only turns tracks down, by the element's volume.
// Before the limiter, both decks together go through the equaliser: its preamp, then a band
// for each of BANDS (the lowest and highest as shelves). Off, every band is at 0 dB, which
// leaves the sound as it is.
type Chain = {
  ctx: AudioContext
  fades: GainNode[]
  levels: GainNode[]
  cuts: GainNode[]
  meters: AnalyserNode[]
  /** What goes out, each channel (left, right), after the limiter: the live meter. */
  outs: AnalyserNode[]
  limiter: DynamicsCompressorNode
  pre: GainNode
  bands: BiquadFilterNode[]
}
let chain: Chain | null = null
let levelling: Levelling = NO_LEVELLING
let equaliser: Equaliser = currentEqualiser()

function makeChain(): Chain | null {
  if (chain) return chain
  if (typeof window === 'undefined' || !('AudioContext' in window)) return null
  try {
    const ctx = new AudioContext()
    const limiter = ctx.createDynamicsCompressor()
    limiter.connect(ctx.destination)
    // (Listened to only: what goes out, for the sound level panel's live meter.)
    const outSplit = ctx.createChannelSplitter(2)
    limiter.connect(outSplit)
    const outs = [0, 1].map((channel) => {
      const out = ctx.createAnalyser()
      out.fftSize = OUT_SAMPLES
      outSplit.connect(out, channel)
      return out
    })
    const pre = ctx.createGain()
    const bands = BANDS.map((hz, i) => {
      const band = ctx.createBiquadFilter()
      band.type = i === 0 ? 'lowshelf' : i === BANDS.length - 1 ? 'highshelf' : 'peaking'
      band.frequency.value = hz
      band.Q.value = 1.41 // (an octave wide)
      return band
    })
    bands.reduce<AudioNode>((from, band) => from.connect(band), pre).connect(limiter)
    const fades: GainNode[] = []
    const levels: GainNode[] = []
    const cuts: GainNode[] = []
    const meters: AnalyserNode[] = []
    for (const d of getDecks()) {
      const source = ctx.createMediaElementSource(d.el)
      // (How loud its track is, for the sound level panel: before the fades and levelling, in
      // one channel, as the server measures it.)
      const meter = ctx.createAnalyser()
      meter.fftSize = METER_SAMPLES
      meter.channelCount = 1
      meter.channelCountMode = 'explicit'
      source.connect(meter)
      meters.push(meter)
      // (Its fades: drawn by the audio thread, smoothly, whatever the page is doing.)
      const fade = ctx.createGain()
      fade.gain.value = d.gain
      const level = ctx.createGain()
      source.connect(fade).connect(level)
      level.connect(pre)
      const split = ctx.createChannelSplitter(2)
      level.connect(split)
      const mid = ctx.createGain()
      mid.gain.value = 0.5
      split.connect(mid, 0)
      split.connect(mid, 1)
      const low = ctx.createBiquadFilter()
      low.type = 'highpass'
      low.frequency.value = 160
      const high = ctx.createBiquadFilter()
      high.type = 'lowpass'
      high.frequency.value = 7000
      const cut = ctx.createGain()
      cut.gain.value = 0
      const merge = ctx.createChannelMerger(2)
      mid.connect(low).connect(high).connect(cut)
      cut.connect(merge, 0, 0)
      cut.connect(merge, 0, 1)
      merge.connect(pre)
      fades.push(fade)
      levels.push(level)
      cuts.push(cut)
    }
    chain = { ctx, fades, levels, cuts, meters, outs, limiter, pre, bands }
    tuneChain()
    return chain
  } catch {
    return null
  }
}

/** The limiter (on: catches anything over -1 dB; off: lets everything through) and the output
 * (stereo when downmixing, else as many channels as the device has). The limiter is also on
 * while the equaliser turns anything up, whatever levelling's own says: a band at +6 dB on a
 * track mastered to the top would clip. */
function tuneChain() {
  if (!chain) return
  const { limiter, ctx } = chain
  const on = levelling.limiter || (equaliser.on && boost(equaliser) > 0)
  limiter.threshold.value = on ? -1 : 0
  limiter.knee.value = 0
  limiter.ratio.value = on ? 20 : 1
  limiter.attack.value = 0.002
  limiter.release.value = 0.15
  ctx.destination.channelCount = levelling.downmix ? 2 : Math.max(2, ctx.destination.maxChannelCount)
  ctx.destination.channelInterpretation = 'speakers'
  // The equaliser: moved to where it's set over a moment, so a slider being dragged doesn't click.
  const at = ctx.currentTime
  chain.pre.gain.setTargetAtTime(equaliser.on ? gainOf(equaliser.preamp) : 1, at, 0.03)
  chain.bands.forEach((band, i) => band.gain.setTargetAtTime(equaliser.on ? (equaliser.gains[i] ?? 0) : 0, at, 0.03))
}

const safari = () => typeof window !== 'undefined' && 'WebKitPlaybackTargetAvailabilityEvent' in window

// --- the sound level panel -------------------------------------------------------------------

/** Samples each level is taken over: about two thirds of a second (the server's ramps take
 * half a second each). */
const METER_SAMPLES = 32768
let meterBuffer: Float32Array<ArrayBuffer> | null = null

/** A deck playing, for the sound level panel. `role`: the track playing, the one ending under
 * the next, or the one coming in. `db`: how loud it is now (dB, full scale), heard as it
 * plays; null where the sound can't be heard here (Safari, a browser without Web Audio). */
export type DeckLevel = {
  item: QueueItem
  role: 'playing' | 'outgoing' | 'incoming'
  db: number | null
  at: number
  length: number
}

/** The sound level panel's on: the sound chain is made, so the decks can be heard (not in
 * Safari: see above). */
export function setMetering(on: boolean) {
  if (on && !safari()) makeChain()
}

/** The decks playing now, the one playing first. None while casting. */
export function deckLevels(): DeckLevel[] {
  if (!decks || remote) return []
  const out: DeckLevel[] = []
  for (const k of [live, 1 - live]) {
    const d = decks[k]
    if (d.el.paused || !d.item || d.item.item_id !== d.itemId) continue
    const role = k === live ? (handover?.from === d ? 'outgoing' : 'playing') : handover?.to === d ? 'incoming' : 'outgoing'
    out.push({ item: d.item, role, db: heardDb(k), at: d.el.currentTime, length: d.el.duration })
  }
  return out
}

function heardDb(k: number): number | null {
  const meter = chain?.meters[k]
  if (!meter) return null
  if (meterBuffer?.length !== meter.fftSize) meterBuffer = new Float32Array(meter.fftSize)
  meter.getFloatTimeDomainData(meterBuffer)
  let sum = 0
  for (const v of meterBuffer) sum += v * v
  const power = sum / meterBuffer.length
  return power > 0 ? Math.max(-90, 10 * Math.log10(power)) : -90
}

/** Samples the live meter reads at a time: about 46 ms at 44.1 kHz. */
const OUT_SAMPLES = 2048
let outBuffer: Float32Array<ArrayBuffer> | null = null

/** One channel of what goes out now: its peak and its RMS (dB, full scale; −90 for silence). */
export type OutputLevel = { peak: number; rms: number }

/** What goes out now, left and right, after the fades, levelling, equaliser and limiter (the
 * sound level panel's live meter). None where it can't be heard here: casting, Safari, a
 * browser without Web Audio, or before anything has played. */
export function outputLevels(): OutputLevel[] | null {
  if (!chain || remote) return null
  return chain.outs.map((out) => {
    if (outBuffer?.length !== out.fftSize) outBuffer = new Float32Array(out.fftSize)
    out.getFloatTimeDomainData(outBuffer)
    let sum = 0
    let peak = 0
    for (const v of outBuffer) {
      sum += v * v
      const a = Math.abs(v)
      if (a > peak) peak = a
    }
    const power = sum / outBuffer.length
    return {
      peak: peak > 0 ? Math.max(-90, 20 * Math.log10(peak)) : -90,
      rms: power > 0 ? Math.max(-90, 10 * Math.log10(power)) : -90,
    }
  })
}

/** Whether the equaliser can work here: it needs the sound chain, which Safari doesn't get
 * (see above), nor a browser without Web Audio. */
export const equaliserWorks = () => typeof window !== 'undefined' && 'AudioContext' in window && !safari()

/** Whether what's playing goes through the equaliser's curve (it's on, and the chain's there). */
export const equalised = () => equaliser.on && chain !== null && remote === null

// The equaliser as it's set (this browser's): now, and whenever it's changed.
function applyEqualiser(next: Equaliser) {
  equaliser = next
  if (next.on && equaliserWorks()) makeChain()
  tuneChain()
}
watchEqualiser(applyEqualiser)

/** The levelling chosen (Layout, from the player's settings). */
export function setLevelling(next: Levelling) {
  levelling = next
  if (!safari() && (next.on || next.downmix || next.dsd > 0 || equaliser.on)) makeChain()
  tuneChain()
  applyVolume()
}

/** A deck's track's gain (linear): in the chain, its level; else folded into its volume. */
function levelOf(d: Deck): number {
  const at = d.itemId === null ? -1 : state.items.findIndex((x) => x.item_id === d.itemId)
  if (at < 0) return 1
  return gainOf(trackDb(state.items[at], levelling, asAlbum(state.items, at), Boolean(chain) && levelling.limiter))
}

/** The gain loudness levelling plays a track at (dB), or null when it isn't levelled (it's
 * off, or there's no loudness for the track): for the signal path. */
export function levelOfTrack(item: QueueItem): number | null {
  if (!levelling.on || item.gain == null) return null
  const at = state.items.findIndex((x) => x.item_id === item.item_id)
  return trackDb(item, levelling, at >= 0 && asAlbum(state.items, at), Boolean(chain) && levelling.limiter)
}

/** Turn the voice down (karaoke), or back. Where Web Audio can't, nothing changes. */
export function setVoiceQuieter(on: boolean) {
  if (!chain && !on) return
  const c = makeChain()
  if (!c) return
  if (c.ctx.state === 'suspended') void c.ctx.resume()
  for (const cut of c.cuts) cut.gain.setTargetAtTime(on ? -1 : 0, c.ctx.currentTime, 0.08)
  applyVolume()
}

// --- casting: a remote player (a Chromecast) instead of the decks ------------------------------

/** What casting does (player/cast.ts): a song to play there, and the usual. */
export type Remote = {
  load: (item: QueueItem, at: number, autoplay: boolean) => Promise<void>
  play: () => void
  pause: () => void
  seek: (seconds: number) => void
  volume: (volume: number, muted: boolean) => void
}

let remote: Remote | null = null
let heard = { t: 0, at: 0 } // the TV's time, and when it said so

export function isCasting(): boolean {
  return remote !== null
}

/** Hand playing over to a TV, or back: the same song, the same place, playing if it was (back
 * here, paused: whoever stopped casting may be anywhere). */
export async function setRemote(next: Remote | null): Promise<void> {
  const wasPlaying = state.status === 'playing' || state.status === 'loading'
  const at = remote || !decks ? state.position : playing().el.currentTime
  if (next && decks) {
    dropFading()
    for (const d of decks)
      if (!d.el.paused) {
        if (d === playing()) ownPause = true
        d.el.pause()
      }
  }
  remote = next
  heard = { t: at, at: performance.now() }
  if (!current()) return
  if (next) next.volume(state.volume, state.muted)
  await playIndex(state.index, { at, autoplay: Boolean(next) && wasPlaying })
}

/** The TV says where it is. */
export function remoteTime(seconds: number) {
  if (!remote) return
  heard = { t: seconds, at: performance.now() }
  set({ position: seconds })
}

/** The TV says what it's doing. */
export function remoteState(what: 'playing' | 'paused' | 'buffering') {
  if (!remote) return
  heard = { t: playingTime(), at: performance.now() }
  const status = what === 'buffering' ? 'loading' : what
  if (status === state.status) return
  set({ status })
  timeline(what)
}

/** The TV played the song to its end. */
export function remoteEnded() {
  if (remote) void songEnded()
}

function applyVolume() {
  if (remote) remote.volume(state.volume, state.muted)
  if (!decks) return
  decks.forEach((d, i) => {
    const level = levelOf(d)
    if (chain) {
      chain.levels[i].gain.value = level
      // (Its fade's gain: drawn by the ramp while one runs, else where the deck's gain is.)
      if (!ramps.has(d)) {
        const g = chain.fades[i].gain
        g.cancelScheduledValues(0) // (a curve still running too)
        g.value = d.gain
      }
      if (chain.ctx.state === 'suspended' && !d.el.paused) void chain.ctx.resume()
    }
    // (Without the chain, the element's volume can only turn a track down: never past 1; and
    // it carries the fades, in steps.)
    d.el.volume = Math.max(0, Math.min(1, state.volume * (chain ? 1 : d.gain * Math.min(1, level))))
    d.el.muted = state.muted
  })
}

// --- fades (phase 4: sweet fades, and when you skip) ------------------------------------------

let fades: FadeOptions = { on: true, seconds: 15, onSkip: true }

/** The fade settings the engine follows (Settings → Play; kept up to date by the app). */
export function setFades(next: FadeOptions) {
  fades = next
  // (Fades are smoothest drawn by Web Audio: the chain, where it's fine to have one.)
  if (!safari() && (next.on || next.onSkip)) makeChain()
}

const ramps = new Map<Deck, () => void>()

/**
 * A deck's fade over `seconds`, along `curve` (progress 0 to 1 → level), then `done`. With the
 * Web Audio chain the curve's drawn by the audio thread, sample by sample: smooth, whatever the
 * page is doing (a timer in a tab out of sight runs once a second). Without it (Safari), the
 * element's volume steps along it, from a worker's timer that isn't slowed like that.
 */
function ramp(deck: Deck, seconds: number, curve: (p: number) => number, done?: () => void) {
  stopRamp(deck)
  const t0 = Date.now()
  const at = decks ? decks.indexOf(deck) : -1
  const g = chain && at >= 0 ? chain.fades[at].gain : null
  let drawn = false
  if (chain && g && seconds > 0) {
    const points = new Float32Array(Math.max(2, Math.round(seconds * 60)))
    points.forEach((_, k) => (points[k] = Math.max(0, curve(k / (points.length - 1)))))
    try {
      g.cancelScheduledValues(0) // (any curve still running: a new one may not overlap it)
      g.setValueCurveAtTime(points, chain.ctx.currentTime, seconds)
      drawn = true
    } catch {
      // (Not drawn: stepped below instead.)
    }
  }
  const step = () => {
    const p = seconds > 0 ? (Date.now() - t0) / (seconds * 1000) : 1
    deck.gain = curve(Math.min(1, p))
    if (!chain) applyVolume()
    else if (g && !drawn) g.value = deck.gain
    if (p >= 1) {
      stopRamp(deck)
      applyVolume()
      done?.()
    }
  }
  ramps.set(deck, ticking(step))
  step()
}

function stopRamp(deck: Deck) {
  const stop = ramps.get(deck)
  ramps.delete(deck)
  stop?.()
}

/** `fn` every 25 ms till the returned function's called: from a worker's timer where there can
 * be one (a page's own timers run once a second in a tab out of sight), else the page's. */
function ticking(fn: () => void): () => void {
  if (typeof Worker === 'undefined' || typeof URL.createObjectURL !== 'function') {
    const t = setInterval(fn, 25)
    return () => clearInterval(t)
  }
  try {
    const src = URL.createObjectURL(new Blob(['setInterval(() => postMessage(0), 25)'], { type: 'text/javascript' }))
    const worker = new Worker(src)
    worker.onmessage = fn
    return () => {
      worker.terminate()
      URL.revokeObjectURL(src)
    }
  } catch {
    const t = setInterval(fn, 25)
    return () => clearInterval(t)
  }
}

/** Let go of a deck (its song stops, its fade ends). */
function release(deck: Deck) {
  stopRamp(deck)
  deck.el.pause()
  deck.el.removeAttribute('src')
  deck.itemId = null
  deck.gain = 1
}

/** The track before, still playing out (or fading out) under the playing one: gone (paused or
 * stopped). */
function dropFading() {
  if (!decks) return
  settleHandover()
  for (const d of decks) if (d !== playing() && (ramps.has(d) || !d.el.paused)) release(d)
}

/** In the playing track's quiet ending, the next one starts (if it's loaded and they aren't
 * gapless on an album). Neither one's volume changes. */
function maybeFade(el: HTMLAudioElement) {
  if (!fades.on || handover || state.status !== 'playing' || state.repeat === 'one' || !Number.isFinite(el.duration)) return
  const now = current()
  const next = state.items[state.index + 1]
  if (!now || !next || spare().itemId !== next.item_id || lateSeek === now.item_id) return
  const [from, to] = [withRamps(now), withRamps(next)]
  const plan = fadePlan(from, to, fades)
  if (!plan || el.duration - el.currentTime > plan.start) return
  const shownAfter = handoverAfter(plan, from, to)
  log(
    `In the quiet ending of ${named(now)}: ${named(next)} starts ${secs(plan.start)} before the end ` +
      `(quiet ending ${secs(quietSpan(from.end_ramp, fades.quietEnd) ?? 0)}, quiet intro ${secs(quietSpan(to.start_ramp, fades.quietStart) ?? 0)}), ` +
      `shown after ${secs(shownAfter)}` +
      (plan.cut ? `; the ending fades out over ${secs(plan.cut.seconds)} from ${secs(plan.cut.after)} in` : ''),
  )
  void playIndex(state.index + 1, { overlap: { shownAfter, cut: plan.cut } })
}

/** What the next fade will be, for dev mode's panel: the playing track's quiet ending, the
 * next one's quiet intro, the plan, and how long till the next starts (seconds). `why`: why
 * there's no plan. */
export type FadeOutlook = {
  next: QueueItem | null
  tail: number | null
  intro: number | null
  plan: FadePlan | null
  startsIn: number | null
  why: string | null
}

export function fadeOutlook(): FadeOutlook {
  const now = current()
  const next = state.items[state.index + 1] ?? null
  const none = (why: string): FadeOutlook => ({ next, tail: null, intro: null, plan: null, startsIn: null, why })
  if (!now) return none('Nothing’s playing.')
  if (!next) return none('Nothing’s next in the queue.')
  if (!fades.on) return none('Smooth fades are off: the next starts as this one ends.')
  if (gapless(now, next)) return none('From the same album: gapless, no fade.')
  if (state.repeat === 'one') return none('Repeating this track.')
  const [from, to] = [withRamps(now), withRamps(next)]
  const tail = quietSpan(from.end_ramp, fades.quietEnd)
  const intro = quietSpan(to.start_ramp, fades.quietStart)
  const plan = fadePlan(from, to, fades)
  const el = decks ? playing().el : null
  const left = el && Number.isFinite(el.duration) ? el.duration - el.currentTime : null
  return {
    next,
    tail,
    intro,
    plan,
    startsIn: plan && left !== null ? Math.max(0, left - plan.start) : null,
    why:
      tail === null
        ? 'This track’s loudness isn’t measured yet: the next starts as it ends.'
        : plan
          ? null
          : 'No quiet ending to overlap: the next starts as this one ends.',
  }
}

/** How long before the playing track ends the next is loaded (seconds): in time for its fade,
 * a long quiet ending's too. */
function preloadLead(): number {
  const now = current()
  const tail = now && fades.on ? (quietSpan(withRamps(now).end_ramp, fades.quietEnd) ?? 0) : 0
  return Math.max(PRELOAD_LEFT_S, fades.seconds + 20, tail + fades.seconds + 20)
}

/** A long quiet ending (on `deck`) going out under the next track (on `next`; see fadePlan):
 * from `after` seconds on, over `seconds`, then let go. Not if the next one isn't playing. */
let cutting: ReturnType<typeof setTimeout> | undefined
function cutEnding(deck: Deck, next: Deck, cut: NonNullable<FadePlan['cut']>) {
  clearTimeout(cutting)
  const itemId = deck.itemId
  cutting = setTimeout(() => {
    if (deck.itemId !== itemId || deck.el.paused || next.el.paused) return
    log(`The long quiet ending of ${named(deck.item)} fades out over ${secs(cut.seconds)}`)
    const was = deck.gain
    ramp(
      deck,
      cut.seconds,
      (p) => was * fadeOut(p),
      () => deck !== playing() && release(deck),
    )
  }, cut.after * 1000)
}

// --- what's shown while the next track starts ----------------------------------------------

/** Two tracks overlapping: the incoming one (`item`, on `to`) plays, but the outgoing one (on
 * `from`, still the playing deck) is shown until `at`, when the incoming one is the louder. */
let handover: { from: Deck; to: Deck; item: QueueItem; at: number; silent: boolean } | null = null
/** With a silent intro: how long the incoming track takes to come in, and the outgoing one to
 * go out, as it takes over (seconds; short, but not a click). */
const TAKE_OVER_IN_S = 0.3
const TAKE_OVER_OUT_S = 1

/** The incoming song shown now (its time, or anything done to what's playing, has come). */
function settleHandover() {
  const h = handover
  if (!h || !decks) return
  handover = null
  // (It couldn't be loaded: the outgoing one plays out, and the next is tried as it ends.)
  if (h.to.itemId !== h.item.item_id) return log(`${named(h.item)} couldn’t be loaded: the one before plays out`)
  log(`Shown: ${named(h.item)}${h.silent ? ' (silent until now: it comes in, the one before goes out)' : ''}`)
  timeline('stopped')
  live = decks.indexOf(h.to)
  if (h.silent) {
    // (Silent till now: it comes in, and the one before goes out.)
    ramp(h.to, TAKE_OVER_IN_S, fadeIn)
    if (!h.from.el.paused) {
      const was = h.from.gain
      ramp(
        h.from,
        TAKE_OVER_OUT_S,
        (p) => was * fadeOut(p),
        () => h.from !== playing() && release(h.from),
      )
    }
  }
  const index = state.items.findIndex((x) => x.item_id === h.item.item_id)
  const length = Number.isFinite(h.to.el.duration) ? h.to.el.duration : (h.item.duration_ms ?? 0) / 1000
  set({
    index: index < 0 ? state.index + 1 : index,
    position: h.to.el.currentTime,
    duration: length,
    status: h.to.el.paused ? 'loading' : 'playing',
  })
  mediaSession(h.item)
  remember()
  measureAhead()
  if (!h.to.el.paused) timeline('playing')
  void windowAround(h.item.item_id).then(() => {
    void topUp()
    void djAfter(h.item)
  })
}

/** The fade undone (a seek in the song still shown): it plays on as it was; the incoming song
 * is let go, and loaded again as its turn comes. */
function cancelHandover() {
  const h = handover
  if (!h) return
  handover = null
  clearTimeout(cutting)
  stopRamp(h.from)
  h.from.gain = 1
  release(h.to)
  applyVolume()
}

// A song moved to near its end: it plays out (no fade into the next starts at once).
let lateSeek: number | null = null

// --- each song's ramps (how its intro and ending go), measured with its levels ---------------

const measured = new Map<number, { start: number[][]; end: number[][] }>()

/** A track's ramps as measured, let go (they were measured again): asked for afresh. */
export function forgetRamps(itemKey: number) {
  measured.delete(itemKey)
}

/** A song with its ramps: its own (Plex gave them), else as measured, when they've come. */
function withRamps(item: QueueItem): QueueItem {
  if (item.start_ramp?.length || item.end_ramp?.length) return item
  const found = measured.get(item.item_key)
  return found ? { ...item, start_ramp: found.start, end_ramp: found.end } : item
}

/** Ask for a track's ramps, ahead of its fades (once a track; read from the file the first
 * time). */
function measure(item: QueueItem | undefined) {
  if (!item || state.libraryId === null || item.start_ramp?.length || item.end_ramp?.length || measured.has(item.item_key)) return
  const key = item.item_key
  measured.set(key, { start: [], end: [] }) // (asked: none till they come, or when it has none)
  if (measured.size > 1000) measured.delete(measured.keys().next().value!)
  fetchRamps(state.libraryId, key)
    .then((found) => measured.has(key) && measured.set(key, found))
    .catch(() => measured.delete(key)) // (asked again another time)
}

/** The playing track's ramps and the next two's, asked for as soon as they're queued: ready
 * long before their fades. */
function measureAhead() {
  for (let k = 0; k < MEASURE_AHEAD; k++) measure(state.items[state.index + k])
}
const MEASURE_AHEAD = 3

/** A skip's fade into the song at `to` (in the queue's window), when something's playing. */
const skipping = (to: number, press: Press = 'click') =>
  state.status === 'playing' ? (skipFade(fades, press, state.items[to]) ?? undefined) : undefined

// Formats no browser plays (converted for it).
const NEVER_PLAYED = ['dsd', 'ape', 'wavpack', 'wma', 'tta', 'mpc', 'dca', 'dts', 'mp2']

/** Whether this browser plays the track's file as it is (Chrome and Firefox don't play ALAC;
 * none plays DSD, APE or WavPack). */
export function browserPlays(item: QueueItem): boolean {
  const codec = (item.codec ?? '').toLowerCase()
  if (NEVER_PLAYED.some((prefix) => codec.startsWith(prefix))) return false
  const probe = document.createElement('audio')
  const type: Record<string, string> = {
    flac: 'audio/flac',
    mp3: 'audio/mpeg',
    aac: 'audio/mp4; codecs="mp4a.40.2"',
    alac: 'audio/mp4; codecs="alac"',
    opus: 'audio/ogg; codecs="opus"',
    vorbis: 'audio/ogg; codecs="vorbis"',
    pcm: 'audio/wav',
  }
  const mime = type[codec]
  return !mime || probe.canPlayType(mime) !== ''
}

/** What a track is converted to for this browser and the person's quality (null: as it is). */
export function streamTarget(item: QueueItem): Target | null {
  return targetFor(item, browserPlays(item))
}

// AirPlay: an Apple TV fetches what it plays itself (it can't sign in), and shows a video's
// picture. So while AirPlay is on, each track is its now-playing screen (a still video, by a
// signed key); a speaker just plays its sound.
let tv: { libraryId: number; base: string } | null = null
let tvWanted = false

/** Where a deck gets a track from: its now-playing screen while AirPlay is on, else the stream. */
function sourceFor(item: QueueItem): string {
  if (tv && tv.libraryId === state.libraryId)
    return `${tv.base}/${item.item_key}.mp4${isLossless((item.codec ?? '').toLowerCase()) ? '?l=1' : ''}`
  return streamUrl(state.libraryId!, item.item_key, streamTarget(item))
}

/** The playing track again, from where it is (its source has changed). */
function reloadPlaying() {
  const item = current()
  if (!decks || !item) return
  const deck = playing()
  if (deck.itemId !== item.item_id) return
  const at = deck.el.currentTime
  const was = !deck.el.paused
  deck.el.src = sourceFor(item)
  if (at > 0) deck.el.addEventListener('loadedmetadata', () => (deck.el.currentTime = at), { once: true })
  if (was) void deck.el.play().catch(() => undefined)
}

/** AirPlay on or off (airplay.ts): tracks become their now-playing screens, or back. */
export async function setAirPlayScreen(on: boolean): Promise<void> {
  tvWanted = on
  if (!on) {
    if (tv) {
      tv = null
      reloadPlaying()
    }
    return
  }
  const libraryId = state.libraryId
  if (libraryId === null || tv?.libraryId === libraryId) return
  try {
    const base = await airplayBase(libraryId)
    if (!tvWanted || state.libraryId !== libraryId) return
    tv = { libraryId, base }
    reloadPlaying()
  } catch {
    // (no key: the sound only, as before)
  }
}

// --- playing ------------------------------------------------------------------------------

/** After a pause this long, the stream's connection is likely gone (a proxy or the server
 * closes one that's idle): resuming asks for the track again, from where it was. */
const STALE_AFTER_MS = 60_000
/** Playing, but not moving on for this long: the stream's asked for again. */
const STUCK_AFTER_MS = 15_000
// When the music was paused (null while it plays).
let pausedSince: number | null = null

/** The deck's track asked for again, from where it is (a new connection: the old one's gone). */
function reconnect(deck: Deck, item: QueueItem) {
  log(`${named(item)} asked for again: its sound had stopped coming`)
  const at = deck.el.currentTime || state.position
  deck.el.src = sourceFor(item)
  if (at > 0) deck.el.addEventListener('loadedmetadata', () => (deck.el.currentTime = at), { once: true })
}

/** The Web Audio chain, let go again if it was stopped: before anything was clicked, or by the
 * computer sleeping (nothing's heard through it till then, and the music doesn't move). */
function wakeChain() {
  const now = chain?.ctx.state as string | undefined
  if (chain && (now === 'suspended' || now === 'interrupted')) void chain.ctx.resume().catch(() => undefined)
}

// The playing deck, waiting for its stream: asked for again if it hasn't moved on in a while.
let stuckTimer: ReturnType<typeof setTimeout> | undefined
function watchStuck(deck: Deck) {
  clearTimeout(stuckTimer)
  const [at, itemId] = [deck.el.currentTime, deck.itemId]
  stuckTimer = setTimeout(() => {
    const item = current()
    if (deck !== playing() || deck.el.paused || !item || deck.itemId !== itemId || itemId !== item.item_id) return
    if (deck.el.currentTime !== at) return
    reconnect(deck, item)
    void deck.el.play().catch(() => undefined)
  }, STUCK_AFTER_MS)
}

// A pause the engine makes itself (handing over to the next song) isn't the listener pausing.
let ownPause = false

function load(deck: Deck, item: QueueItem, at = 0) {
  if (deck.itemId !== item.item_id) {
    deck.itemId = item.item_id
    deck.item = item
    deck.el.src = sourceFor(item)
    applyVolume() // (its own level)
    if (at > 0) deck.el.addEventListener('loadedmetadata', () => (deck.el.currentTime = at), { once: true })
  } else if (deck.el.readyState >= 1) {
    deck.el.currentTime = at // (the same song again: from the start, or from `at`)
  }
}

/** Play the song at `index` in `items` (from `at` seconds), on the deck that has it loaded if
 * one does. */
async function playIndex(
  index: number,
  {
    at = 0,
    autoplay = true,
    fade,
    overlap,
  }: {
    at?: number
    autoplay?: boolean
    fade?: { out: number; in: number }
    overlap?: { shownAfter: number; cut?: FadePlan['cut'] }
  } = {},
): Promise<void> {
  const item = state.items[index]
  if (!item) return
  if (handover) {
    // (The track starting, chosen while it does, as Next does: it's simply shown now.)
    const incoming = handover.item
    settleHandover()
    if (item.item_id === incoming.item_id && at === 0 && current()?.item_id === item.item_id) return
  }
  const outgoing = remote || oneDeck ? null : playing()
  // An overlap: the outgoing track stays shown until the incoming one is the louder.
  const deferring = Boolean(
    overlap && autoplay && outgoing && !outgoing.el.paused && outgoing.itemId !== null && outgoing.itemId !== item.item_id,
  )
  const before = current()
  if (before && before.item_id !== item.item_id && state.status !== 'idle' && !deferring) timeline('stopped')
  if (remote) {
    set({ index, position: at, duration: (item.duration_ms ?? 0) / 1000, status: autoplay ? 'loading' : 'paused' })
    heard = { t: at, at: performance.now() }
    mediaSession(item)
    remember()
    await windowAround(item.item_id)
    void topUp()
    void djAfter(item)
    try {
      await remote.load(item, at, autoplay)
    } catch (error) {
      set({ status: 'paused', error: errorMessage(error) })
    }
    return
  }
  if (deferring) {
    // (Both at full volume: the outgoing one plays out, and is let go as it ends. With a silent
    // intro, the incoming one is silent until it takes over.)
    const [old, incoming] = [playing(), spare()]
    const silent = Boolean(fades.silentIntro)
    stopRamp(incoming)
    incoming.gain = silent ? 0 : 1
    load(incoming, item, at)
    applyVolume()
    handover = { from: old, to: incoming, item, at: Date.now() + overlap!.shownAfter * 1000, silent }
    if (overlap!.cut) cutEnding(old, incoming, overlap!.cut)
    stopAudio() // (a preview playing stops)
    try {
      await incoming.el.play()
    } catch {
      // (Not played: the outgoing one plays out, and this is tried again as its turn comes.)
    }
    return
  }
  const old = playing()
  // A fade: the song before goes on, fading out, on its deck, while this one comes in on the other.
  const crossing = !oneDeck && Boolean(fade && autoplay && !old.el.paused && old.itemId !== null && old.itemId !== item.item_id)
  if (!oneDeck && (spare().itemId === item.item_id || crossing)) live = 1 - live // (already loaded: hand over)
  const deck = playing()
  if (crossing) {
    const from = old.gain
    ramp(
      old,
      fade!.out,
      (p) => from * fadeOut(p),
      () => old !== playing() && release(old),
    )
  } else {
    if (!old.el.paused) {
      ownPause = deck === old
      old.el.pause()
    }
    if (deck !== old) release(old)
  }
  log(
    crossing
      ? `Fading into ${named(item)} (out over ${secs(fade!.out)}, in over ${secs(fade!.in)})`
      : `Playing ${named(item)}${at > 0 ? ` from ${secs(at)}` : ''}`,
  )
  stopRamp(deck)
  deck.gain = crossing ? 0 : 1
  applyVolume()
  set({ index, position: at, duration: (item.duration_ms ?? 0) / 1000, status: autoplay ? 'loading' : 'paused' })
  load(deck, item, at)
  measureAhead()
  mediaSession(item)
  remember()
  // (The music starts first: what's around it in the queue, a station's next songs and the
  // DJ's come while it does.)
  const around = windowAround(item.item_id).then(() => {
    void topUp()
    void djAfter(item)
  })
  if (autoplay) {
    stopAudio() // (a preview playing stops)
    if (crossing) ramp(deck, fade!.in, fadeIn)
    try {
      await deck.el.play()
    } catch {
      set({ status: 'paused' })
    }
  }
  await around
}

function preloadNext() {
  measureAhead()
  if (oneDeck) return
  const next = state.items[state.index + 1]
  if (!next || spare().itemId === next.item_id) return
  load(spare(), next)
}

async function songEnded(): Promise<void> {
  const [now, next] = [current(), state.items[state.index + 1]]
  log(`${named(now)} ended${now && next && gapless(now, next) ? ': the next from the same album follows gapless' : ''}`)
  timeline('stopped', state.duration)
  if (state.repeat === 'one') return playIndex(state.index)
  return advance(1)
}

// Songs that failed in a row: a few and it stops (the server is likely down), rather
// than racing through the whole queue.
let failures = 0
const MAX_FAILURES = 3

// Songs tried a second time already (once each: a failure can be a moment's).
const retried = new Set<number>()

async function cantPlay(): Promise<void> {
  const item = current()
  const deck = playing()
  if (item && state.libraryId !== null && !retried.has(item.item_id)) {
    retried.add(item.item_id)
    log(`${named(item)} couldn’t be played: tried again`)
    const at = state.position
    const wasPlaying = state.status === 'playing' || state.status === 'loading'
    deck.el.src = sourceFor(item)
    if (at > 0) deck.el.addEventListener('loadedmetadata', () => (deck.el.currentTime = at), { once: true })
    if (wasPlaying) void deck.el.play().catch(() => undefined)
    return
  }
  timeline('stopped')
  failures += 1
  if (failures >= MAX_FAILURES) {
    failures = 0
    playing().el.pause()
    set({ status: 'paused', error: 'Tracks can’t be played right now: Humpback may be down. Try again in a while.' })
    log(`${MAX_FAILURES} tracks in a row couldn’t be played: stopped`)
    return
  }
  log(`${named(item)} couldn’t be played: skipped`)
  set({ error: item ? `${item.title} couldn’t be played: skipped.` : null })
  return advance(1)
}

/** On by `step` songs; at the end of the queue, round again (repeat all) or stop. */
async function advance(step: 1 | -1, fade?: { out: number; in: number }): Promise<void> {
  const next = state.index + step
  if (state.items[next]) return playIndex(next, { fade })
  if (step === 1 && state.items.length && state.index >= 0) {
    // Maybe the window just ends here: read more around the playing song.
    await windowAround(current()!.item_id, true)
    if (state.items[state.index + 1]) return playIndex(state.index + 1, { fade })
    if (state.station) {
      await topUp(true)
      if (state.items[state.index + 1]) return playIndex(state.index + 1, { fade })
    }
    if (state.repeat === 'all' && source && state.libraryId !== null) return start(state.libraryId, source, state.label)
    if (await autoplay()) return
  }
  if (step === 1) finish()
}

/** Autoplay: what you started has ended, so something carries on: after an album, the
 * artist's next (or previous) album as the setting says, round again after the newest (the
 * oldest next) or the oldest (the newest); else (an artist's only album) a radio of the last
 * track. Not after a radio, nor tracks picked one by one. Whether it did. */
async function autoplay(): Promise<boolean> {
  const item = current()
  const libraryId = state.libraryId
  const was = source
  if (!options.autoplay || !item || libraryId === null || !was || was.kind === 'songs') return false
  if (was.kind === 'album' && was.key && options.albums !== 'radio') {
    const album = await fetchAlbumNeighbour(libraryId, was.key, options.albums, true).catch(() => null)
    if (album) {
      autoStarting = true
      await start(libraryId, { kind: 'album', key: album.item_key }, album.title)
      return true
    }
  }
  await startItemRadio(libraryId, 'song', item.item_key, item.title, true)
  return state.station !== null // (nothing for it to play: it just ends)
}

// The next start() is autoplay's.
let autoStarting = false

function finish() {
  playing().el.pause()
  set({ status: 'paused', position: 0 })
  timeline('stopped')
  remember()
}

/** Keep `WINDOW` songs either side of the playing one (reading again near either end). */
async function windowAround(itemId: number, force = false) {
  const i = state.items.findIndex((x) => x.item_id === itemId)
  const near = i < 3 || i > state.items.length - 6
  if (!force && !near) return
  if (state.libraryId === null || state.queueId === null) return
  const queueId = state.queueId
  try {
    const q = await fetchQueue(state.libraryId, queueId, itemId, WINDOW)
    // (The answer can come after the music's moved on, on a slow network say: then it's the
    // track playing now that's shown as playing, not the one it was asked for; and nothing
    // of a queue that's been replaced since.)
    if (state.queueId !== queueId) return
    const now = current()?.item_id ?? itemId
    if (now !== itemId && !q.items.some((x) => x.item_id === now)) return
    take(q, now)
  } catch {
    // (not fatal: the songs already known still play)
  }
}

function take(q: Queue, itemId: number | null) {
  const at = itemId === null ? q.items.findIndex((x) => x.item_id === q.selected_item_id) : q.items.findIndex((x) => x.item_id === itemId)
  set({
    queueId: q.queue_id,
    version: q.version,
    items: q.items,
    index: at < 0 ? 0 : at,
    total: q.total,
    shuffled: q.shuffled,
  })
  measureAhead()
}

// --- what the app calls -------------------------------------------------------------------

// The player's settings the engine follows (Settings → Play; kept up to date by the app).
const options: PlayerOptions = { autoplay: true, albums: 'next' }
type PlayerOptions = { autoplay: boolean; albums: 'next' | 'previous' | 'radio' }

/** The settings the engine follows: autoplay (and what after an album). */
export function setPlayerOptions(next: PlayerOptions) {
  Object.assign(options, next)
}

/** Start playing something: songs, an album, a playlist or an artist. (A
 * station starts with `startStation`.) */
export async function start(libraryId: number, what: QueueSource, label: string | null = null): Promise<void> {
  keepBefore()
  if (state.status !== 'idle' && current()) timeline('stopped')
  source = what
  djDone.clear()
  const radio = false
  set({
    libraryId,
    status: 'loading',
    label,
    error: null,
    station: null,
    radio,
    repeat: radioRepeat(radio),
    dj: [],
    close: [],
    moar: [],
    autoplayed: autoStarting,
  })
  autoStarting = false
  try {
    const q = await createQueue(libraryId, what)
    take(q, null)
    await playIndex(state.index)
  } catch (error) {
    set({ status: state.items.length ? 'paused' : 'idle', error: errorMessage(error) })
  }
}

/** What was started (a saved session keeps it, to say what it was). */
export function playingSource(): QueueSource | null {
  return source
}

/** A station of Humpback's that was playing: what it plays, what it has played (oldest
 * first) and how long it had been on (the energy arc's place). */
export type StationSnapshot = {
  id: number | null
  name: string
  spec: StationSpec
  rules: StationRules
  played: number[]
  elapsed_s: number
}

/** The station playing, as a saved session keeps it (null: none). */
export function playingStation(): StationSnapshot | null {
  const st = state.station
  if (!st) return null
  return {
    id: st.id,
    name: st.name,
    spec: st.spec,
    rules: st.rules,
    played: radioPlayed.slice(-500),
    elapsed_s: Math.max(0, Math.round((Date.now() - st.startedAt) / 1000)),
  }
}

export type Resumable = {
  queueId: number
  itemId: number
  position: number
  label: string | null
  source: QueueSource | null
  songs: number[]
  station?: StationSnapshot | null
}

/** Carry on a saved session: the queue if it's still there (a radio goes on), at the same
 * song and the same place in it; if it's gone, the saved songs, from the one that was playing.
 * A station of Humpback's goes on from where it was, keeping a few songs ahead again. */
export async function resumeSession(libraryId: number, s: Resumable): Promise<void> {
  keepBefore()
  if (state.status !== 'idle' && current()) timeline('stopped')
  source = s.station ? null : s.source
  const st = s.station
  radioPlayed = st ? [...st.played] : []
  radioIds = []
  const radio = Boolean(st)
  set({
    libraryId,
    status: 'loading',
    label: s.label,
    error: null,
    station: st ? { id: st.id, name: st.name, spec: specOf(st.spec), rules: st.rules, startedAt: Date.now() - st.elapsed_s * 1000 } : null,
    radio,
    repeat: radioRepeat(radio),
    dj: [],
    close: [],
    moar: [],
    autoplayed: false,
  })
  try {
    const q = await fetchQueue(libraryId, s.queueId, s.itemId, WINDOW)
    if (!q.items.some((x) => x.item_id === s.itemId)) throw new Error('gone')
    take(q, s.itemId)
  } catch {
    try {
      const songs: QueueSource = { kind: 'songs', item_keys: s.songs }
      if (!st) {
        source = songs
        set({ radio: false })
      }
      take(await createQueue(libraryId, songs), null)
    } catch (error) {
      set({ status: state.items.length ? 'paused' : 'idle', station: null, radio: false, error: errorMessage(error) })
      return
    }
  }
  // (The station's songs ahead are its own: turning its dials replaces them.)
  if (st) radioIds = state.items.slice(state.index).map((x) => x.item_id)
  await playIndex(state.index, { at: s.position })
}

/** What played before what's playing was started, to go back to (a mistaken tap on a radio,
 * say): kept in this tab only. */
let before: (Resumable & { libraryId: number }) | null = null
const KEEP_BEFORE = 50

/** Something new is starting: keep what's loaded now (the queue, the track and the place in it,
 * a station's history) to go back to. With nothing loaded, the one kept before stays. */
function keepBefore() {
  const item = current()
  if (!item || state.libraryId === null || state.queueId === null) return
  before = {
    libraryId: state.libraryId,
    queueId: state.queueId,
    itemId: item.item_id,
    position: Math.floor(state.position),
    label: state.label,
    source,
    songs: state.items.slice(state.index, state.index + KEEP_BEFORE).map((x) => x.item_key),
    station: playingStation(),
  }
  set({ previous: { label: state.label } })
}

/** Go back to what played before what's playing was started, where it was. What's playing now
 * is kept in its place, so going back again returns to it. */
export async function goBack(): Promise<void> {
  const b = before
  if (!b) return
  before = null
  set({ previous: null })
  await resumeSession(b.libraryId, b)
}

// --- stations (Humpback's own radio) ---------------------------------------------------

/** Whether the library's tracks have their sound analysed (kept up to date by the app): without
 * it the server plays a station without its DJ and sound dials, and the DJs put nothing in. */
let analysed = true
export function setAnalysed(next: boolean) {
  analysed = next
}

/** Start one of Humpback's stations (or a draft of one): its first song, and it keeps a few
 * ahead as it plays. */
export async function startStation(
  libraryId: number,
  station: { id: number | null; name: string; spec: StationSpec; rules: StationRules },
  autoplayed = false,
): Promise<void> {
  keepBefore()
  if (state.status !== 'idle' && current()) timeline('stopped')
  source = null
  radioPlayed = []
  radioIds = []
  const playing: PlayingStation = { ...station, spec: specOf(station.spec), startedAt: Date.now() }
  set({
    libraryId,
    status: 'loading',
    label: station.name,
    error: null,
    station: playing,
    radio: true,
    repeat: radioRepeat(true),
    dj: [],
    close: [],
    autoplayed,
  })
  try {
    // (Without the analysis it plays on without its DJ and sound dials: said, unless it has
    // none, or it started by itself.)
    if (!analysed && !autoplayed && usesSound(playing.spec)) showNote(NO_ANALYSIS_NOTE)
    // (Only the first song, so it plays sooner: the rest come once it does, as it goes on.)
    const songs = await fetchRadioNext(libraryId, playing.spec, [], 1, 0)
    if (!songs.length) throw new Error(`${station.name} has nothing to play (is everything left out?).`)
    const keys = songs.map((x) => x.item_key)
    const q = await createQueue(libraryId, { kind: 'songs', item_keys: keys })
    radioPlayed = keys
    radioIds = q.items.map((x) => x.item_id)
    const bridges = new Set(songs.filter((x) => x.bridge).map((x) => x.item_key))
    take(q, null)
    set({ dj: q.items.filter((x) => bridges.has(x.item_key)).map((x) => x.item_id) })
    await playIndex(state.index)
  } catch (error) {
    set({
      status: state.items.length ? 'paused' : 'idle',
      station: null,
      radio: false,
      // (Autoplay with nothing to go on to just ends.)
      error: autoplayed
        ? null
        : error instanceof ApiError
          ? errorMessage(error)
          : error instanceof Error
            ? error.message
            : errorMessage(error),
    })
  }
}

/** An artist's, an album's or a track's radio: a station that starts there and goes on to
 * what sounds like it. It isn't kept: its dials can be turned while it plays. */
export function startItemRadio(
  libraryId: number,
  kind: 'artist' | 'album' | 'song',
  key: number,
  title: string,
  autoplayed = false,
): Promise<void> {
  const spec: StationSpec = {
    source: { kind, ref: key },
    dj: 'bridge',
    left_out: [],
    dials: { ...NO_DIALS },
    own_dials: {},
    instrument: null,
    without: [],
  }
  return startStation(libraryId, { id: null, name: `${title} radio`, spec, rules: { queue: 'shown', skip: true, back: true } }, autoplayed)
}

let topping: Promise<void> | null = null
/** A station keeps a few songs ahead: more from the radio, at the end of the queue. */
function topUp(force = false): Promise<void> {
  if (topping) return topping
  const st = state.station
  if (!st || state.libraryId === null || state.queueId === null || !current()) return Promise.resolve()
  const ahead = state.items.length - state.index - 1
  if (ahead >= AHEAD && !force) return Promise.resolve()
  const [libraryId, queueId, playingId] = [state.libraryId, state.queueId, current()!.item_id]
  topping = (async () => {
    try {
      // What it has played and what's in the queue (MOAR!'s and yours too), the last the
      // song to go on from.
      const inQueue = state.items.map((x) => x.item_key)
      const history = [...radioPlayed.filter((k) => !inQueue.includes(k)), ...inQueue]
      const elapsed = (Date.now() - st.startedAt) / 1000 + Math.max(0, ahead) * 240
      const songs = await fetchRadioNext(libraryId, st.spec, history, Math.max(1, AHEAD - Math.max(0, ahead)), elapsed)
      if (!songs.length || state.queueId !== queueId) return
      const had = new Set(state.items.map((x) => x.item_id))
      const keys = songs.map((x) => x.item_key)
      const q = await addToQueue(libraryId, queueId, keys, null)
      const added = q.items.filter((x) => !had.has(x.item_id) && keys.includes(x.item_key))
      const bridges = new Set(songs.filter((x) => x.bridge).map((x) => x.item_key))
      radioPlayed.push(...keys)
      radioIds.push(...added.map((x) => x.item_id))
      set({
        version: q.version,
        total: q.total,
        dj: [...state.dj, ...added.filter((x) => bridges.has(x.item_key)).map((x) => x.item_id)],
      })
      await windowAround(playingId, true)
      if (decks) spare().itemId = null // (what's next may have changed)
      remember()
    } catch {
      // (it tries again with the next song)
    } finally {
      topping = null
    }
  })()
  return topping
}

let tuning: Promise<void> = Promise.resolve()
/** Turn the playing station's dials, or change its DJ: the songs it picked further ahead go
 * (the next one stays, already on its way; so do MOAR!'s and yours), and new ones come,
 * leaning the new way. A new DJ first takes out the last one's tracks that haven't played,
 * and starts with what's playing now. */
export function tuneStation(turned: Partial<Pick<StationSpec, 'dials' | 'own_dials' | 'instrument' | 'dj'>>): Promise<void> {
  const st = state.station
  if (!st) return Promise.resolve()
  const newDj = turned.dj !== undefined && turned.dj !== st.spec.dj
  set({ station: { ...st, spec: { ...st.spec, ...turned } } })
  if (newDj) {
    djDone.clear()
    set({ close: [] }) // (the last DJ's word on it)
  }
  tuning = tuning.then(async () => {
    if (newDj) {
      await dropDjTracks()
      const playing = current()
      if (playing) await djAfter(playing)
    }
    const [libraryId, queueId, item] = [state.libraryId, state.queueId, current()]
    if (libraryId === null || queueId === null || !item) return
    const drop = state.items.slice(state.index + 2).filter((x) => radioIds.includes(x.item_id))
    try {
      for (const x of drop) await removeFromQueue(libraryId, queueId, x.item_id)
    } catch {
      // (what couldn't be taken out stays)
    }
    const gone = new Set(drop.map((x) => x.item_id))
    radioIds = radioIds.filter((id) => !gone.has(id))
    radioPlayed = radioPlayed.filter((k) => !drop.some((x) => x.item_key === k))
    set({ dj: state.dj.filter((id) => !gone.has(id)) })
    await windowAround(item.item_id, true)
    await topUp(true)
  })
  return tuning
}

// The items the DJ on what's playing has seen to (its tracks went in after them, or it had none).
const djDone = new Set<number>()

/** The DJ that plays along: a station's own, when it's one of those (the radio does the
 * Roadie and the energy arc itself), else the one on what's playing. */
function playingDj(): GuestDj | null {
  return state.station ? playsAlong(state.station.spec.dj) : state.guestDj
}

/** The DJ that plays along: as one of yours (or the station's) starts (not one a DJ or MOAR!
 * put in), its tracks go in right after it, on the way to the next of yours. */
async function djAfter(item: QueueItem): Promise<void> {
  const dj = playingDj()
  if (!dj || state.libraryId === null || state.queueId === null) return
  if (djDone.has(item.item_id) || state.dj.includes(item.item_id) || state.moar.includes(item.item_id)) return
  djDone.add(item.item_id)
  const [libraryId, queueId] = [state.libraryId, state.queueId]
  const at = state.items.findIndex((x) => x.item_id === item.item_id)
  const next = state.items.slice(at + 1).find((x) => !state.dj.includes(x.item_id) && !state.moar.includes(x.item_id))
  try {
    const { songs, close } = await fetchGuestDj(libraryId, {
      dj,
      after: item.item_key,
      next: next?.item_key ?? null,
      avoid: state.items.map((x) => x.item_key),
    })
    if (state.queueId !== queueId || playingDj() !== dj) return
    if (close && next) set({ close: [...state.close, { after: item.item_id, next: next.item_id }] })
    if (!songs.length) return
    const had = new Set(state.items.map((x) => x.item_id))
    const keys = songs.map((x) => x.item_key)
    const q = await addToQueue(libraryId, queueId, keys, item.item_id)
    const added = q.items.filter((x) => !had.has(x.item_id) && keys.includes(x.item_key)).map((x) => x.item_id)
    set({ version: q.version, total: q.total, dj: [...state.dj, ...added] })
    await windowAround(current()?.item_id ?? item.item_id, true)
    if (decks) spare().itemId = null // (what's next has changed)
    remember()
  } catch {
    // (No DJ this time: the queue plays on as it was. Said, so it isn't a mystery.)
    if (playingDj() === dj) showNote('The DJ couldn’t add its tracks this time')
  }
}

/** The DJ on what's playing (kept in this browser): it starts with what's playing now. A
 * different DJ (or none) first takes out the tracks the last one put in that haven't played
 * yet; the one playing stays. */
export function setGuestDj(dj: GuestDj | null): Promise<void> {
  const was = state.guestDj
  set({ guestDj: dj })
  try {
    if (dj) localStorage.setItem(GUEST_DJ_KEY, dj)
    else localStorage.removeItem(GUEST_DJ_KEY)
  } catch {
    // private browsing: just for now
  }
  djDone.clear()
  if (was !== dj) set({ close: [] }) // (the last DJ's word on it)
  djChange = djChange.then(async () => {
    if (was && was !== dj) await dropDjTracks()
    const item = current()
    if (dj && item && state.guestDj === dj) await djAfter(item)
  })
  return djChange
}

// DJ changes, one after another (the old DJ's tracks go before the new one's come).
let djChange: Promise<void> = Promise.resolve()

/** Takes the DJ's tracks after the playing one out of the queue. */
async function dropDjTracks(): Promise<void> {
  const [libraryId, queueId, item] = [state.libraryId, state.queueId, current()]
  if (libraryId === null || queueId === null || !item) return
  const drop = state.items.slice(state.index + 1).filter((x) => state.dj.includes(x.item_id))
  if (!drop.length) return
  const gone = new Set<number>()
  try {
    for (const x of drop) {
      await removeFromQueue(libraryId, queueId, x.item_id)
      gone.add(x.item_id)
    }
  } catch {
    // (what couldn't be taken out stays)
  }
  if (state.queueId !== queueId) return
  set({ dj: state.dj.filter((id) => !gone.has(id)) })
  await windowAround(item.item_id, true)
  if (decks) spare().itemId = null // (what's next has changed)
  remember()
}

/** Songs right after the playing one (in this order), or at the end of the queue; with
 * nothing playing, they play. */
export async function queueSongs(libraryId: number, itemKeys: number[], where: 'next' | 'end', label: string | null = null): Promise<void> {
  const item = current()
  if (!item || state.libraryId !== libraryId || state.queueId === null || !itemKeys.length) {
    return start(libraryId, { kind: 'songs', item_keys: itemKeys }, label)
  }
  try {
    const q = await addToQueue(libraryId, state.queueId, itemKeys, where === 'next' ? item.item_id : null)
    set({ version: q.version, total: q.total })
    await windowAround(item.item_id, true)
    if (decks) spare().itemId = null // (what's next may have changed)
  } catch (error) {
    set({ error: errorMessage(error) })
  }
}

/** MOAR!: one more song like this one (by the person's MOAR! settings), right after the
 * playing song and any MOAR! added before it, in that order. */
export async function moar(): Promise<void> {
  const item = current()
  if (!item || state.libraryId === null || state.queueId === null) return
  const [libraryId, queueId] = [state.libraryId, state.queueId]
  let after = item.item_id
  for (let i = state.index + 1; i < state.items.length && state.moar.includes(state.items[i].item_id); i++) after = state.items[i].item_id
  try {
    const pick = await fetchMoar(
      libraryId,
      item.item_key,
      state.items.map((x) => x.item_key),
    )
    const had = new Set(state.items.map((x) => x.item_id))
    const q = await addToQueue(libraryId, queueId, [pick.item_key], after)
    const added = q.items.find((x) => x.item_key === pick.item_key && !had.has(x.item_id))
    set({ version: q.version, total: q.total, moar: added ? [...state.moar, added.item_id] : state.moar })
    await windowAround(item.item_id, true)
    if (decks) spare().itemId = null // (what's next has changed)
    const what = [pick.artist, `“${pick.title}”`].filter(Boolean).join(' · ')
    showNote(after === item.item_id ? `MOAR! ${what} plays next` : `MOAR! ${what} plays after the other MOAR! tracks`)
  } catch (error) {
    set({ error: error instanceof ApiError && error.status === 404 ? 'MOAR! has nothing new to add for this one.' : errorMessage(error) })
  }
}

let noteTimer: ReturnType<typeof setTimeout> | undefined
/** A passing word in the bar (a few seconds; longer with something to do about it). */
export function showNote(text: string, action: { label: string; run: () => void } | null = null) {
  clearTimeout(noteTimer)
  set({ note: text, noteAction: action })
  noteTimer = setTimeout(() => set({ note: null, noteAction: null }), action ? 8000 : 4500)
}

export function pause() {
  log('Paused')
  if (remote) return remote.pause()
  dropFading()
  playing().el.pause()
}

export function resume() {
  if (!current()) return
  log('Resumed')
  if (remote) return remote.play()
  stopAudio()
  wakeChain()
  const deck = playing()
  const item = current()!
  if (deck.itemId !== item.item_id) return void playIndex(state.index, { at: state.position })
  if (pausedSince !== null && Date.now() - pausedSince > STALE_AFTER_MS) reconnect(deck, item)
  pausedSince = null
  void deck.el.play().catch(() => set({ status: 'paused' }))
}

export function toggle() {
  if (state.status === 'playing' || state.status === 'loading') pause()
  else resume()
}

/** Whether skipping is allowed (a station's "real radio" rules can turn it off). */
export function canSkip(): boolean {
  return state.station?.rules.skip ?? true
}

/** Whether going back is allowed (likewise). */
export function canGoBack(): boolean {
  return state.station?.rules.back ?? true
}

/** The next song: a click skips or fades into it, and so does a long press, as the settings say. */
export function next(press: Press = 'click') {
  if (!canSkip()) return
  const fade = skipping(state.index + 1, press)
  log(`Next ${press === 'hold' ? 'held down' : 'clicked'}: ${fade ? 'fades' : 'skips at once'}`)
  void advance(1, fade)
}

/** Back to the start of the song, or (in its first 3 seconds) to the one before. */
export function previous() {
  if (!canGoBack()) return
  log('Previous clicked')
  if (state.position > 3 || state.index <= 0) return seek(0)
  void playIndex(state.index - 1, { fade: skipping(state.index - 1) })
}

/** Whether what's ahead in the queue can be changed (moved, taken out): not on a station that
 * hides it or plays on as a radio does. */
export function canEditQueue(player: { station: PlayingStation | null } = state): boolean {
  return !player.station || (player.station.rules.queue === 'shown' && player.station.rules.skip)
}

/** Takes a track out of the queue (not the one playing). What it was and where, for Undo. */
export async function removeQueueItem(itemId: number): Promise<{ itemKey: number; after: number | null } | null> {
  const [libraryId, queueId, item] = [state.libraryId, state.queueId, current()]
  const i = state.items.findIndex((x) => x.item_id === itemId)
  if (libraryId === null || queueId === null || !item || i < 0 || itemId === item.item_id || !canEditQueue()) return null
  const gone = state.items[i]
  const after = i > 0 ? state.items[i - 1].item_id : null
  // (Gone at once; put back if the server says no.)
  const was = state.items
  set({
    items: state.items.filter((x) => x.item_id !== itemId),
    index: i < state.index ? state.index - 1 : state.index,
    total: Math.max(0, state.total - 1),
  })
  measureAhead()
  try {
    await removeFromQueue(libraryId, queueId, itemId)
  } catch (error) {
    if (state.queueId === queueId) set({ items: was, index: was.findIndex((x) => x.item_id === item.item_id), total: state.total + 1 })
    throw error
  }
  set({ dj: state.dj.filter((id) => id !== itemId), moar: state.moar.filter((id) => id !== itemId) })
  if (state.queueId === queueId) await windowAround(item.item_id, true)
  if (decks) spare().itemId = null // (what's next may have changed)
  remember()
  return { itemKey: gone.item_key, after }
}

/** Puts a track back (Undo): after the item it was after (null: the start). */
export async function putBackInQueue(itemKey: number, after: number | null): Promise<void> {
  const [libraryId, queueId, item] = [state.libraryId, state.queueId, current()]
  if (libraryId === null || queueId === null || !item) return
  const q = await addToQueue(libraryId, queueId, [itemKey], after)
  set({ version: q.version, total: q.total })
  await windowAround(item.item_id, true)
  if (decks) spare().itemId = null
  remember()
}

/** Takes a track out of the queue, saying so, with Undo. */
export async function removeWithUndo(itemId: number): Promise<void> {
  const title = state.items.find((x) => x.item_id === itemId)?.title ?? 'the track'
  try {
    const gone = await removeQueueItem(itemId)
    if (!gone) return
    showNote(`Took “${title}” out of the queue`, {
      label: 'Undo',
      run: () => {
        set({ note: null, noteAction: null })
        putBackInQueue(gone.itemKey, gone.after).catch((error) => showError(errorMessage(error)))
      },
    })
  } catch (error) {
    showError(errorMessage(error))
  }
}

/** Moves a track (not the one playing) to after another (null: the start). */
export async function moveQueueItem(itemId: number, after: number | null): Promise<void> {
  const [libraryId, queueId, item] = [state.libraryId, state.queueId, current()]
  if (libraryId === null || queueId === null || !item || itemId === item.item_id || itemId === after || !canEditQueue()) return
  const from = state.items.findIndex((x) => x.item_id === itemId)
  if (from < 0) return
  // (In its place at once; as the server has it after.)
  const rest = state.items.filter((x) => x.item_id !== itemId)
  const to = after === null ? 0 : rest.findIndex((x) => x.item_id === after) + 1
  const items = [...rest.slice(0, to), state.items[from], ...rest.slice(to)]
  set({ items, index: items.findIndex((x) => x.item_id === item.item_id) })
  try {
    const q = await moveInQueue(libraryId, queueId, itemId, after)
    set({ version: q.version })
  } finally {
    if (state.queueId === queueId) await windowAround(item.item_id, true)
    if (decks) spare().itemId = null
    remember()
  }
}

export function jumpTo(itemId: number) {
  const i = state.items.findIndex((x) => x.item_id === itemId)
  if ((i > state.index && !canSkip()) || (i < state.index && !canGoBack())) return
  if (i >= 0) void playIndex(i, { fade: skipping(i) })
}

/** Whether the song can be moved to there: a station that can't be skipped can't be jumped
 * ahead in either, and one that can't go back, not back. */
export function canSeek(to: number): boolean {
  return to > state.position ? canSkip() : to < state.position ? canGoBack() : true
}

export function seek(seconds: number) {
  const to = Math.max(0, Math.min(seconds, state.duration || seconds))
  if (!canSeek(to)) return
  cancelHandover()
  // Moved to near its end, it plays out: the next starts as it ends, not at once with a fade.
  const now = current()
  const next = state.items[state.index + 1]
  const plan = now && next ? fadePlan(withRamps(now), withRamps(next), fades) : null
  lateSeek = now && plan && state.duration - to <= plan.start + 1 ? now.item_id : null
  log(`Moved to ${secs(to)}${lateSeek !== null ? ': near the end, so it plays out with no fade' : ''}`)
  if (remote) {
    remote.seek(to)
    heard = { t: to, at: performance.now() }
  } else {
    const deck = playing()
    if (deck.itemId === current()?.item_id) deck.el.currentTime = to
  }
  set({ position: to })
  timeline(state.status === 'playing' ? 'playing' : 'paused')
}

export function setVolume(volume: number) {
  set({ volume: Math.max(0, Math.min(1, volume)), muted: false })
  applyVolume()
  remember()
}

export function toggleMute() {
  set({ muted: !state.muted })
  applyVolume()
  remember()
}

/** A station played as the radio is (no skipping): no shuffling it, nor repeating. */
export function radioLike(player: { station: PlayingStation | null } = state): boolean {
  return Boolean(player.station && !player.station.rules.skip)
}

/** Repeat: off, all, this track, and round again. On a radio, just off and this track. */
export function cycleRepeat() {
  if (radioLike()) return
  if (state.radio) set({ repeat: state.repeat === 'off' ? 'one' : 'off' })
  else set({ repeat: state.repeat === 'off' ? 'all' : state.repeat === 'all' ? 'one' : 'off' })
  remember()
}

/** A radio starting: repeating all would mean nothing on it, so that's off. */
function radioRepeat(radio: boolean): Repeat {
  return radio && state.repeat === 'all' ? 'off' : state.repeat
}

export async function toggleShuffle() {
  if (state.libraryId === null || state.queueId === null || state.radio) return
  const item = current()
  try {
    const q = await shuffleQueue(state.libraryId, state.queueId, !state.shuffled)
    take(q, item?.item_id ?? null)
    if (decks) spare().itemId = null // (what's next has changed)
  } catch (error) {
    set({ error: errorMessage(error) })
  }
}

/** Stop and close the player (the bar goes). */
export function stop() {
  if (current()) timeline('stopped')
  if (decks) for (const d of decks) release(d)
  source = null
  radioPlayed = []
  radioIds = []
  set({
    libraryId: null,
    queueId: null,
    items: [],
    index: -1,
    total: 0,
    status: 'idle',
    position: 0,
    duration: 0,
    label: null,
    error: null,
    station: null,
    radio: false,
    dj: [],
    close: [],
    moar: [],
    autoplayed: false,
  })
  localStorage.setItem(STORE_KEY, JSON.stringify({ volume: state.volume, muted: state.muted, repeat: state.repeat }))
  if ('mediaSession' in navigator) navigator.mediaSession.metadata = null
}

/** Say something went wrong (in the bar, or on its own when nothing's playing). */
export function showError(message: string) {
  set({ error: message })
}

export function dismissError() {
  set({ error: null })
}

/** After a reload: the queue and the place in it, paused (playing needs a tap), or playing on
 * when the page reloaded itself while it played (see `handOver`). */
export async function restore(): Promise<void> {
  const s = loadSaved()
  const carry = carriesOn()
  if (state.queueId !== null || !s.libraryId || !s.queueId || !s.itemId) return
  set({
    libraryId: s.libraryId,
    label: s.label ?? null,
    station: s.station ?? null,
    radio: Boolean(s.station),
  })
  try {
    const q = await fetchQueue(s.libraryId, s.queueId, s.itemId, WINDOW)
    take(q, s.itemId)
    const item = current()
    if (!item || item.item_id !== s.itemId) throw new Error('gone')
    set({ position: s.position ?? 0, duration: (item.duration_ms ?? 0) / 1000, status: 'paused' })
    mediaSession(item)
    if (carry) await playIndex(state.index, { at: s.position ?? 0 })
  } catch {
    stop() // (the queue's gone: they're kept only so long)
  }
}

// --- carrying on through a reload ------------------------------------------------------------

const CARRY_ON_KEY = 'humpback-carry-on'
/** How soon the page has to be back for the music to carry on (a slow server, say). */
const CARRY_ON_WITHIN_MS = 30_000

/** The whole page is about to load again (the desktop app's Reload fully, or an update): keep
 * the place to the second, and whether it was playing, so the page carries on where it was. The
 * music pauses only while the page loads. (Kept for this tab: sessionStorage.) */
export function handOver() {
  if (remote) return // (on a Chromecast or AirPlay: it plays on there, not here)
  remember()
  const playing = state.status === 'playing' || state.status === 'loading'
  try {
    sessionStorage.setItem(CARRY_ON_KEY, JSON.stringify({ at: Date.now(), playing }))
  } catch {
    // (Storage turned off: it comes back paused, as after any reload.)
  }
}

/** Whether this page should play on from where the last one was (once: it's forgotten). */
function carriesOn(): boolean {
  try {
    const kept = JSON.parse(sessionStorage.getItem(CARRY_ON_KEY) ?? 'null') as { at?: number; playing?: boolean } | null
    sessionStorage.removeItem(CARRY_ON_KEY)
    return Boolean(kept?.playing && typeof kept.at === 'number' && Date.now() - kept.at < CARRY_ON_WITHIN_MS)
  } catch {
    return false
  }
}

// --- remembering, and telling the server and the system ------------------------------------------

let lastSaved = 0
function remember() {
  const item = current()
  if (!item || state.libraryId === null || state.queueId === null) return
  lastSaved = Date.now()
  const s: Saved = {
    libraryId: state.libraryId,
    queueId: state.queueId,
    itemId: item.item_id,
    position: state.position,
    volume: state.volume,
    muted: state.muted,
    repeat: state.repeat,
    label: state.label,
    source,
    station: state.station,
    radio: state.station ? { played: radioPlayed.slice(-500), ids: radioIds.slice(-200) } : undefined,
  }
  localStorage.setItem(STORE_KEY, JSON.stringify(s))
}

let lastTimeline = 0
function timeline(kind: 'playing' | 'paused' | 'stopped' | 'buffering', at?: number) {
  const item = current()
  if (!item || state.libraryId === null || state.queueId === null) return
  lastTimeline = Date.now()
  void sendTimeline(state.libraryId, {
    queue_id: state.queueId,
    item_id: item.item_id,
    item_key: item.item_key,
    queue_version: state.version,
    state: kind,
    time_ms: Math.round((at ?? state.position) * 1000),
    duration_ms: item.duration_ms ?? Math.round(state.duration * 1000),
  }).catch(() => undefined)
}

// While playing: the server hears every 15 seconds, and the place is remembered.
setInterval(() => {
  if (state.status !== 'playing') return
  if (Date.now() - lastTimeline >= TIMELINE_EVERY_MS) timeline('playing')
  if (Date.now() - lastSaved >= 5_000) remember()
}, 1_000)

function mediaSession(item: QueueItem) {
  if (!('mediaSession' in navigator) || typeof MediaMetadata === 'undefined' || state.libraryId === null) return
  const art = imageUrl(state.libraryId, item.thumb, 512)
  navigator.mediaSession.metadata = new MediaMetadata({
    title: item.title,
    artist: item.artist ?? '',
    album: item.album ?? '',
    artwork: art ? [{ src: new URL(art, location.origin).href, sizes: '512x512' }] : [],
  })
}

function positionToMediaSession() {
  if (!('mediaSession' in navigator) || !navigator.mediaSession.setPositionState) return
  if (!state.duration || !Number.isFinite(state.duration)) return
  try {
    navigator.mediaSession.setPositionState({
      duration: state.duration,
      position: Math.min(state.position, state.duration),
      playbackRate: 1,
    })
  } catch {
    // (some browsers refuse while loading)
  }
}

if (typeof navigator !== 'undefined' && 'mediaSession' in navigator) {
  const handlers: [MediaSessionAction, MediaSessionActionHandler][] = [
    ['play', () => resume()],
    ['pause', () => pause()],
    ['nexttrack', () => next()],
    ['previoustrack', () => previous()],
    ['seekto', (d) => d.seekTime !== undefined && seek(d.seekTime)],
    ['seekforward', (d) => seek(state.position + (d.seekOffset ?? 10))],
    ['seekbackward', (d) => seek(state.position - (d.seekOffset ?? 10))],
    ['stop', () => stop()],
  ]
  for (const [action, handler] of handlers) {
    try {
      navigator.mediaSession.setActionHandler(action, handler)
    } catch {
      // (not every browser has every action)
    }
  }
}

// A preview starting pauses the player (one sound at a time).
onPreviewPlay(() => {
  if (state.status === 'playing' || state.status === 'loading') pause()
})
