import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { ApiError, errorMessage } from '../api/client'
import {
  addToQueue,
  createQueue,
  fetchQueue,
  moveInQueue,
  removeFromQueue,
  sendCommand,
  shuffleQueue,
  type OtherPlayer,
  type Queue,
  type QueueItem,
  type QueueSource,
} from '../api/player'
import type { Schemas } from '../api/client'
import {
  heardAt,
  lineLibrary,
  onCommandAnswer,
  onRated,
  otherPlayers,
  subscribeOtherPlayers,
  useOtherPlayers,
  type Rated,
} from './commands'
import * as engine from './engine'
import { nativeBridge } from './native'
import { playerName } from './playerName'
import { relayed } from './relay'

/**
 * Playing on another of your players (remote control): choose one (the speaker button), and
 * the bar, Now Playing and the queue show what plays there, and their buttons tell it what to
 * do (POST …/players/{player}/commands). What plays here goes on playing.
 *
 * The UI calls this module's controls in place of the engine's: they tell the chosen player,
 * or, with none chosen, do it here. So does what starts something (an album's Play, a
 * station, Play next): the chosen player plays it, until you choose this one again. The
 * chosen player's state comes down the line (player/commands.ts); a press shows at once,
 * until the player says what it did.
 *
 * It lets go of the other player when that one closes.
 */

const QUEUE_WINDOW = 30
/** How long a press shows before the player has said what it did. */
const PRESSED_FOR_MS = 4_000

type Pressed = Partial<Pick<engine.PlayerState, 'status' | 'volume' | 'muted' | 'position'>> & { at: number }

let chosen: string | null = null
let pressed: Pressed | null = null
let version = 0
const listeners = new Set<() => void>()

function changed() {
  version += 1
  for (const l of listeners) l()
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

/** The player the controls are for (its id), or null: this one. */
export function controlling(): string | null {
  return chosen
}

/** Control another of your players (null: this one again). */
export function control(player: string | null) {
  if (relayed('control', player)) return
  if (player === chosen) return
  chosen = player
  pressed = null
  changed()
}

/** The player the controls are for, as the line last said (null: this one). */
export function useControlled(): OtherPlayer | null {
  const id = useSyncExternalStore(subscribe, controlling)
  const others = useOtherPlayers()
  return (id && others.find((p) => p.player === id)) || null
}

function controlled(): OtherPlayer | null {
  return (chosen && otherPlayers().find((p) => p.player === chosen)) || null
}

/** A player, for people: "Studio Mac", "Firefox on macOS", "The iPhone app". */
export function nameOf(p: Pick<OtherPlayer, 'client'>): string {
  const name = playerName(p.client).replace(/^Humpback on /, '')
  return name.charAt(0).toUpperCase() + name.slice(1)
}

/** This player's kind, and what it's called in the list of players. */
export const thisKind = (): OtherPlayer['kind'] => (nativeBridge() ? 'desktop' : 'browser')
export const thisName = () => (nativeBridge() ? 'This computer' : 'This browser')

/** What a player's on, in words. */
export function onNow(p: { title?: string | null; artist?: string | null; playing: boolean } | null): string {
  if (!p?.title) return 'Nothing playing'
  const what = [p.artist, p.title].filter(Boolean).join(' · ')
  return p.playing ? what : `Paused: ${what}`
}

// --- what's shown ----------------------------------------------------------------------------

/** In the mini window (player/mini.ts): what the window that plays shows, worked out there. */
let given: engine.PlayerState | null = null

/** Show this, with the controls for `player` (null: the window that plays). */
export function showPlayer(state: engine.PlayerState, player: string | null) {
  given = state
  chosen = player
  changed()
}

/** What the bar, Now Playing and the queue show: this player, or the one chosen. */
export function useShownPlayer(): engine.PlayerState {
  const own = engine.usePlayer()
  const other = useControlled()
  useSyncExternalStore(subscribe, () => version)
  const libraryId = lineLibrary()
  const queue = useQuery({
    queryKey: ['player', libraryId, 'remote-queue', other?.queue_id, other?.queue_version, other?.item_id],
    queryFn: () => fetchQueue(libraryId!, other!.queue_id!, other!.item_id ?? undefined, QUEUE_WINDOW),
    enabled: given === null && libraryId !== null && other?.queue_id != null,
    placeholderData: (before) => before,
    staleTime: Infinity,
  })
  // (A track rated, here or elsewhere: the other player's queue as read here follows.)
  const qc = useQueryClient()
  useEffect(
    () => onRated((r) => qc.setQueriesData<Queue>({ queryKey: ['player', libraryId, 'remote-queue'] }, (q) => q && withRating(q, r))),
    [qc, libraryId],
  )
  const now = useClock(other !== null && given === null)
  if (given) return given
  if (!other || libraryId === null) return own
  return shownState(own, other, libraryId, queue.data ?? null, now)
}

/** The track on the player the controls are for (its key), in this library: what lists
 * mark as playing. (Lighter than useShownPlayer, for each row of a list.) */
export function usePlayingKey(libraryId: number): number | null {
  const own = engine.usePlayer()
  const other = useControlled()
  if (other) return lineLibrary() === libraryId ? (other.item_key ?? null) : null
  return own.libraryId === libraryId ? (own.items[own.index]?.item_key ?? null) : null
}

/** Now, every half a second while `on` (a playing player's place moves on, and a press
 * stops showing once the player's had time to say what it did). */
function useClock(on: boolean): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!on) return
    const tick = () => setNow(Date.now())
    const timer = setInterval(tick, 500)
    return () => clearInterval(timer)
  }, [on])
  return now
}

/** A queue with a track's new rating (the same queue when it hasn't the track). */
export function withRating(q: Queue, r: Rated): Queue {
  if (!q.items.some((x) => x.item_key === r.item_key)) return q
  return { ...q, items: q.items.map((x) => (x.item_key === r.item_key ? { ...x, user_rating: r.user_rating } : x)) }
}

/** Another player's state, as this player's is kept: its queue around the track it's on, its
 * place counted on while it plays, and what's just been pressed for it. */
export function shownState(own: engine.PlayerState, p: OtherPlayer, libraryId: number, q: Queue | null, now: number): engine.PlayerState {
  const fromQueue = q && q.queue_id === p.queue_id && q.items.some((x) => x.item_id === p.item_id) ? q : null
  // (Until its queue comes: the track on its own, as the line said it.)
  const items = fromQueue?.items ?? (p.item_id != null && p.item_key != null ? [placeholder(p)] : [])
  const index = items.findIndex((x) => x.item_id === p.item_id)
  const duration = (p.duration_ms ?? 0) / 1000
  const heard = heardAt(p.player)
  const press = pressed && pressed.at >= heard && now - pressed.at < PRESSED_FOR_MS ? pressed : null
  const status: engine.PlayerState['status'] = index < 0 ? 'idle' : p.playing ? (p.state === 'buffering' ? 'loading' : 'playing') : 'paused'
  const playing = (press?.status ?? status) === 'playing'
  const from = press?.position !== undefined ? { at: press.position, since: press.at } : { at: p.position_ms / 1000, since: heard }
  const position = Math.max(0, Math.min(duration || Infinity, from.at + (playing ? (now - from.since) / 1000 : 0)))
  return {
    ...own,
    libraryId,
    queueId: p.queue_id ?? null,
    version: fromQueue?.version ?? p.queue_version ?? 1,
    items,
    index,
    total: fromQueue?.total ?? items.length,
    shuffled: fromQueue?.shuffled ?? false,
    repeat: 'off',
    status: press?.status ?? status,
    position,
    duration,
    volume: press?.volume ?? p.volume ?? 1,
    muted: press?.muted ?? p.muted ?? false,
    label: null,
    error: own.error,
    station: null,
    radio: false,
    guestDj: null,
    dj: [],
    moar: [],
    close: [],
    ...(fromQueue ? engine.whatPlaysIt(fromQueue, false) : {}),
    autoplayed: false,
    previous: null,
  }
}

/** What's shown now, for what doesn't draw it (the keyboard shortcuts): the chosen player's
 * state without its queue, or this one's. */
export function getShownPlayer(): engine.PlayerState {
  if (given) return given
  const own = engine.getPlayerState()
  const p = controlled()
  const libraryId = lineLibrary()
  return p && libraryId !== null ? shownState(own, p, libraryId, null, Date.now()) : own
}

function placeholder(p: OtherPlayer): QueueItem {
  return {
    item_id: p.item_id!,
    item_key: p.item_key!,
    title: p.title ?? '',
    artist: p.artist ?? null,
    album: p.album ?? null,
    thumb: p.thumb ?? null,
    duration_ms: p.duration_ms ?? null,
  } as QueueItem
}

// --- the controls ----------------------------------------------------------------------------

type Command = Schemas['PlayerCommandIn']

/** Tell the chosen player; what's pressed shows at once. */
async function tell(command: Command, press: Omit<Pressed, 'at'> = {}): Promise<void> {
  const p = controlled()
  const libraryId = lineLibrary()
  if (!p || libraryId === null) return
  if (Object.keys(press).length) {
    pressed = { ...(pressed && Date.now() - pressed.at < PRESSED_FOR_MS ? pressed : {}), ...press, at: Date.now() }
    changed()
  }
  try {
    await sendCommand(libraryId, p.player, command)
  } catch (error) {
    pressed = null
    changed()
    if (error instanceof ApiError && error.status === 409) {
      engine.showNote(`${nameOf(p)} isn’t open any more`)
      control(null)
    } else engine.showError(errorMessage(error))
  }
}

/** What another player answered, when it couldn't do as told. */
export function failedNote(failed: string, name: string): string {
  switch (failed) {
    case 'needs a click':
      return `Click once in ${name} first: a browser can’t start playing until you do`
    case 'nothing loaded':
      return `Nothing’s loaded on ${name}. Move the music there instead.`
    case 'not allowed':
      return `The radio on ${name} doesn’t allow that`
    case 'not in the queue':
      return `That track isn’t in the queue on ${name} any more`
    default:
      return `${name} couldn’t do that: ${failed}`
  }
}

/** The answers to what this player told the others: a word when one couldn't. */
function followAnswers(): () => void {
  return onCommandAnswer((a) => {
    if (!a.failed) return
    const p = otherPlayers().find((x) => x.player === a.player)
    pressed = null
    changed()
    engine.showNote(failedNote(a.failed, p ? nameOf(p) : 'The other player'))
  })
}

/** How long a chosen player can be gone before it's let go: its line opens again every ten
 * minutes, and it's not open for a moment then. */
const GONE_FOR_MS = 8_000

/** Let go of the chosen player when it closes. */
export function followChosen(): () => void {
  let gone: ReturnType<typeof setTimeout> | undefined
  const offOthers = subscribeOtherPlayers(() => {
    const p = chosen ? otherPlayers().find((x) => x.player === chosen) : null
    if (!chosen || p?.there) {
      clearTimeout(gone)
      gone = undefined
      return
    }
    gone ??= setTimeout(() => {
      gone = undefined
      const still = otherPlayers().find((x) => x.player === chosen)
      if (!chosen || still?.there) return
      engine.showNote(`${still ? nameOf(still) : 'The other player'} closed`)
      control(null)
    }, GONE_FOR_MS)
  })
  const offAnswers = followAnswers()
  return () => {
    clearTimeout(gone)
    offOthers()
    offAnswers()
  }
}

const shown = () => controlled()

export function toggle() {
  if (relayed('toggle')) return
  if (!shown()) return engine.toggle()
  const { status } = getShownPlayer()
  const busy = status === 'playing' || status === 'loading'
  void tell({ command: busy ? 'pause' : 'play' }, { status: busy ? 'paused' : 'playing' })
}

export function next(press?: Parameters<typeof engine.next>[0]) {
  if (relayed('next', press)) return
  if (!shown()) return void engine.next(press)
  void tell({ command: 'next' })
}

export function previous() {
  if (relayed('previous')) return
  if (!shown()) return void engine.previous()
  void tell({ command: 'previous' })
}

export function seek(seconds: number) {
  if (relayed('seek', seconds)) return
  if (!shown()) return engine.seek(seconds)
  const to = Math.max(0, seconds)
  void tell({ command: 'seek', ms: Math.round(to * 1000) }, { position: to })
}

export function setVolume(volume: number) {
  if (relayed('setVolume', volume)) return
  if (!shown()) return engine.setVolume(volume)
  const level = Math.max(0, Math.min(1, volume))
  void tell({ command: 'volume', level, muted: false }, { volume: level, muted: false })
}

export function toggleMute() {
  if (relayed('toggleMute')) return
  const p = shown()
  if (!p) return engine.toggleMute()
  const muted = !(pressed?.muted ?? p.muted ?? false)
  void tell({ command: 'volume', muted }, { muted })
}

export function jumpTo(itemId: number) {
  if (relayed('jumpTo', itemId)) return
  if (!shown()) return void engine.jumpTo(itemId)
  void tell({ command: 'jump', item_id: itemId })
}

/** The chosen player's queue changed (here): it reads it again. */
async function queueChanged(q: Queue) {
  await tell({ command: 'queue', queue_id: q.queue_id, version: q.version })
}

/** Run a change to the chosen player's queue, saying so if it fails. */
async function onTheirQueue(change: (libraryId: number, queueId: number) => Promise<Queue | void>): Promise<void> {
  const p = shown()
  const libraryId = lineLibrary()
  if (!p || p.queue_id == null || libraryId === null) return
  try {
    const q = await change(libraryId, p.queue_id)
    await queueChanged(q ?? (await fetchQueue(libraryId, p.queue_id, p.item_id ?? undefined, 1)))
  } catch (error) {
    engine.showError(errorMessage(error))
  }
}

export async function toggleShuffle(): Promise<void> {
  if (relayed('toggleShuffle')) return
  const p = shown()
  if (!p) return engine.toggleShuffle()
  const libraryId = lineLibrary()
  if (libraryId === null || p.queue_id == null) return
  const q = await fetchQueue(libraryId, p.queue_id, p.item_id ?? undefined, 1).catch(() => null)
  await onTheirQueue((lib, queueId) => shuffleQueue(lib, queueId, !(q?.shuffled ?? false)))
}

export async function moveQueueItem(itemId: number, after: number | null): Promise<void> {
  if (relayed('moveQueueItem', itemId, after)) return
  if (!shown()) return engine.moveQueueItem(itemId, after)
  await onTheirQueue((lib, queueId) => moveInQueue(lib, queueId, itemId, after))
}

export async function removeWithUndo(itemId: number, items: QueueItem[] = []): Promise<void> {
  if (relayed('removeWithUndo', itemId, items)) return
  const p = shown()
  if (!p) return engine.removeWithUndo(itemId)
  const libraryId = lineLibrary()
  // (Not among those given, the quick menu's: the tracks around it, to put it back.)
  const around =
    items.some((x) => x.item_id === itemId) || libraryId === null || p.queue_id == null
      ? items
      : ((await fetchQueue(libraryId, p.queue_id, itemId, 3).catch(() => null))?.items ?? [])
  const at = around.findIndex((x) => x.item_id === itemId)
  const gone = around[at]
  const after = at > 0 ? around[at - 1].item_id : null
  await onTheirQueue((lib, queueId) => removeFromQueue(lib, queueId, itemId))
  if (!gone) return
  engine.showNote(`Took “${gone.title}” out of the queue on ${nameOf(p)}`, {
    label: 'Undo',
    run: () => {
      engine.hideNote()
      void onTheirQueue((lib, queueId) => addToQueue(lib, queueId, [gone.item_key], after))
    },
  })
}

// --- moving the music --------------------------------------------------------------------------

/** Where another player is in its track now (seconds): as the line said, counted on while it
 * plays. */
function placeOf(p: OtherPlayer, now = Date.now()): number {
  const at = p.position_ms / 1000 + (p.playing ? (now - heardAt(p.player)) / 1000 : 0)
  return Math.max(0, p.duration_ms ? Math.min(at, p.duration_ms / 1000) : at)
}

/** Move the music on another player here: this one carries on from its place, and it pauses,
 * then stops once this one plays. The controls are this player's again. */
export async function moveMusicHere(p: OtherPlayer): Promise<void> {
  if (relayed('moveMusicHere', p)) return
  const libraryId = lineLibrary()
  if (p.queue_id == null || p.item_id == null || libraryId === null) return
  control(null)
  await engine.carryOn(libraryId, p.queue_id, p.item_id, placeOf(p), p.player)
}

/** Move what plays here to another of your players: it carries on from here (from this place,
 * playing if this was), this one pauses and then stops once that one plays, and the controls
 * here are that one's. */
export async function moveMusicTo(p: OtherPlayer): Promise<void> {
  if (relayed('moveMusicTo', p)) return
  const s = engine.getPlayerState()
  const item = engine.current()
  const libraryId = lineLibrary()
  if (!item || s.queueId === null || libraryId === null) return
  try {
    await sendCommand(libraryId, p.player, {
      command: 'carry_on',
      queue_id: s.queueId,
      item_id: item.item_id,
      ms: Math.round(engine.playingTime() * 1000),
      playing: s.status === 'playing' || s.status === 'loading',
    })
    control(p.player)
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) engine.showNote(`${nameOf(p)} isn’t open any more`)
    else engine.showError(errorMessage(error))
  }
}

// --- starting something ------------------------------------------------------------------------

type Made = { queue: Queue; itemId?: number | null; at?: number }

/** Play a new queue on another player, from its first track (or `itemId`, `at` seconds in):
 * what plays here plays on. */
async function playThere(p: OtherPlayer, libraryId: number, make: () => Promise<Made>): Promise<void> {
  pressed = { status: 'loading', at: Date.now() }
  changed()
  try {
    const { queue, itemId, at = 0 } = await make()
    const item = itemId ?? queue.selected_item_id ?? queue.items[0]?.item_id
    if (item == null) throw new Error('There’s nothing in it to play.')
    await sendCommand(libraryId, p.player, {
      command: 'carry_on',
      queue_id: queue.queue_id,
      item_id: item,
      ms: Math.round(at * 1000),
      playing: true,
      moved: false,
    })
  } catch (error) {
    pressed = null
    changed()
    if (error instanceof ApiError && error.status === 409) {
      engine.showNote(`${nameOf(p)} isn’t open any more`)
      control(null)
    } else engine.showError(errorMessage(error))
  }
}

/** Play something (as engine.start): songs, an album, a playlist, an artist. */
export function start(libraryId: number, what: QueueSource, label: string | null = null): Promise<void> {
  if (relayed('start', libraryId, what, label)) return Promise.resolve()
  const p = shown()
  if (!p) return engine.start(libraryId, what, label)
  return playThere(p, libraryId, async () => ({ queue: await createQueue(libraryId, what) }))
}

/** Start one of Humpback's stations (as engine.startStation). */
export function startStation(libraryId: number, station: Parameters<typeof engine.startStation>[1]): Promise<void> {
  if (relayed('startStation', libraryId, station)) return Promise.resolve()
  const p = shown()
  if (!p) return engine.startStation(libraryId, station)
  return playThere(p, libraryId, async () => ({ queue: await createQueue(libraryId, engine.stationSource(station)) }))
}

/** An artist's, an album's or a track's radio (as engine.startItemRadio). */
export function startItemRadio(libraryId: number, kind: 'artist' | 'album' | 'song', key: number, title: string): Promise<void> {
  if (relayed('startItemRadio', libraryId, kind, key, title)) return Promise.resolve()
  if (!shown()) return engine.startItemRadio(libraryId, kind, key, title)
  return startStation(libraryId, engine.itemRadio(kind, key, title))
}

/** Tracks right after the playing one, or at the end of the queue (as engine.queueSongs); with
 * nothing loaded, they play. */
export async function queueSongs(libraryId: number, itemKeys: number[], where: 'next' | 'end', label: string | null = null): Promise<void> {
  if (relayed('queueSongs', libraryId, itemKeys, where, label)) return
  const p = shown()
  if (!p) return engine.queueSongs(libraryId, itemKeys, where, label)
  if (p.queue_id == null || p.item_id == null || lineLibrary() !== libraryId || !itemKeys.length) {
    return start(libraryId, { kind: 'songs', item_keys: itemKeys }, label)
  }
  const after = where === 'next' ? p.item_id : null
  await onTheirQueue((lib, queueId) => addToQueue(lib, queueId, itemKeys, after))
}

/** Carry on a saved session (as engine.resumeSession). */
export function resumeSession(libraryId: number, s: engine.Resumable): Promise<void> {
  if (relayed('resumeSession', libraryId, s)) return Promise.resolve()
  const p = shown()
  if (!p) return engine.resumeSession(libraryId, s)
  return playThere(p, libraryId, async () => {
    const { queue, itemId } = await engine.sessionQueue(libraryId, s)
    return { queue, itemId, at: s.position }
  })
}

/** Play on another player (or this one: null), and control it: Play on… in the quick menu. */
export function playOn(player: string | null, play: () => void | Promise<void>): Promise<void> {
  control(player)
  return Promise.resolve(play())
}
