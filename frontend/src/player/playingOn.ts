import { useQuery } from '@tanstack/react-query'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { ApiError, errorMessage } from '../api/client'
import {
  addToQueue,
  fetchQueue,
  moveInQueue,
  removeFromQueue,
  sendCommand,
  shuffleQueue,
  type OtherPlayer,
  type Queue,
  type QueueItem,
} from '../api/player'
import type { Schemas } from '../api/client'
import { heardAt, lineLibrary, onCommandAnswer, otherPlayers, subscribeOtherPlayers, useOtherPlayers } from './commands'
import * as engine from './engine'
import { playerName } from './playerName'

/**
 * Playing on another of your players (remote control): choose one (the speaker button), and
 * the bar, Now Playing and the queue show what plays there, and their buttons tell it what to
 * do (POST …/players/{player}/commands). What plays here goes on playing.
 *
 * The UI calls this module's controls in place of the engine's: they tell the chosen player,
 * or, with none chosen, do it here. The chosen player's state comes down the line
 * (player/commands.ts); a press shows at once, until the player says what it did.
 *
 * It lets go of the other player when that one closes, and when something new starts here.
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

// --- what's shown ----------------------------------------------------------------------------

/** What the bar, Now Playing and the queue show: this player, or the one chosen. */
export function useShownPlayer(): engine.PlayerState {
  const own = engine.usePlayer()
  const other = useControlled()
  useSyncExternalStore(subscribe, () => version)
  const libraryId = lineLibrary()
  const queue = useQuery({
    queryKey: ['player', libraryId, 'remote-queue', other?.queue_id, other?.queue_version, other?.item_id],
    queryFn: () => fetchQueue(libraryId!, other!.queue_id!, other!.item_id ?? undefined, QUEUE_WINDOW),
    enabled: libraryId !== null && other?.queue_id != null,
    placeholderData: (before) => before,
    staleTime: Infinity,
  })
  const now = useClock(other !== null)
  if (!other || libraryId === null) return own
  return shownState(own, other, libraryId, queue.data ?? null, now)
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
      return `The station on ${name} doesn’t allow that`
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

/** Let go of the chosen player when it closes, or when something new starts here. */
export function followChosen(): () => void {
  let gone: ReturnType<typeof setTimeout> | undefined
  let ownQueue = engine.getPlayerState().queueId
  const offEngine = engine.subscribePlayer(() => {
    const q = engine.getPlayerState().queueId
    if (q !== ownQueue && q !== null && chosen) control(null)
    ownQueue = q
  })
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
    offEngine()
    offOthers()
    offAnswers()
  }
}

const shown = () => controlled()

export function toggle() {
  if (!shown()) return engine.toggle()
  const { status } = getShownPlayer()
  const busy = status === 'playing' || status === 'loading'
  void tell({ command: busy ? 'pause' : 'play' }, { status: busy ? 'paused' : 'playing' })
}

export function next(press?: Parameters<typeof engine.next>[0]) {
  if (!shown()) return void engine.next(press)
  void tell({ command: 'next' })
}

export function previous() {
  if (!shown()) return void engine.previous()
  void tell({ command: 'previous' })
}

export function seek(seconds: number) {
  if (!shown()) return engine.seek(seconds)
  const to = Math.max(0, seconds)
  void tell({ command: 'seek', ms: Math.round(to * 1000) }, { position: to })
}

export function setVolume(volume: number) {
  if (!shown()) return engine.setVolume(volume)
  const level = Math.max(0, Math.min(1, volume))
  void tell({ command: 'volume', level, muted: false }, { volume: level, muted: false })
}

export function toggleMute() {
  const p = shown()
  if (!p) return engine.toggleMute()
  const muted = !(pressed?.muted ?? p.muted ?? false)
  void tell({ command: 'volume', muted }, { muted })
}

export function jumpTo(itemId: number) {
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
  const p = shown()
  if (!p) return engine.toggleShuffle()
  const libraryId = lineLibrary()
  if (libraryId === null || p.queue_id == null) return
  const q = await fetchQueue(libraryId, p.queue_id, p.item_id ?? undefined, 1).catch(() => null)
  await onTheirQueue((lib, queueId) => shuffleQueue(lib, queueId, !(q?.shuffled ?? false)))
}

export async function moveQueueItem(itemId: number, after: number | null): Promise<void> {
  if (!shown()) return engine.moveQueueItem(itemId, after)
  await onTheirQueue((lib, queueId) => moveInQueue(lib, queueId, itemId, after))
}

export async function removeWithUndo(itemId: number, items: QueueItem[] = []): Promise<void> {
  const p = shown()
  if (!p) return engine.removeWithUndo(itemId)
  const at = items.findIndex((x) => x.item_id === itemId)
  const gone = items[at]
  const after = at > 0 ? items[at - 1].item_id : null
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
  const libraryId = lineLibrary()
  if (p.queue_id == null || p.item_id == null || libraryId === null) return
  control(null)
  await engine.carryOn(libraryId, p.queue_id, p.item_id, placeOf(p), p.player)
}

/** Move what plays here to another of your players: it carries on from here (from this place,
 * playing if this was), this one pauses and then stops once that one plays, and the controls
 * here are that one's. */
export async function moveMusicTo(p: OtherPlayer): Promise<void> {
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
