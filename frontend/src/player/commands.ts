import { useSyncExternalStore } from 'react'
import { openLine, type CommandAnswer, type OtherPlayer, type PlayerCommand } from '../api/player'
import { canStartSound } from './startSound'
import { getPlayerState, setItemRating, subscribePlayer, told } from './engine'

/**
 * This player's line to the server (server-sent events, GET …/player/line): open while the
 * app is, it's a player the person's others can choose, and tell what to do. Down it come
 * what it's told (`command`), the person's other players as they change (`player`), answers
 * to what it told them (`answer`), and tracks the person rated, here or elsewhere (`rated`):
 * this player's stars follow, and its remote's for the player it controls.
 *
 * It's opened for the library that's playing here, or else the one chosen. When it drops it's
 * opened again, at once after the server closes it (every ten minutes), and after a few
 * seconds when it fails (or closes at once), longer each time, up to a minute. What it's told
 * while the line is down comes in the timeline's answer instead (engine.ts).
 *
 * The line says whether this player can start sound without a click: once someone clicks in a
 * tab that couldn't, it opens another that can.
 */

const RETRY_MS = 3_000
const SHORTEST_MS = 5_000 // a line closed sooner than this counts as failing
const RETRY_MOST_MS = 60_000

/** A track the person rated (0 to 10; null: no rating now). */
export type Rated = { item_key: number; user_rating: number | null }

/** What's come down the line so far, by kind of event, and what's left of an event still
 * coming. Events it doesn't know are left out. */
export function readEvents(text: string): {
  commands: PlayerCommand[]
  players: OtherPlayer[]
  answers: CommandAnswer[]
  rated: Rated[]
  rest: string
} {
  const blocks = text.replace(/\r\n?/g, '\n').split('\n\n')
  const rest = blocks.pop() ?? ''
  const read = {
    commands: [] as PlayerCommand[],
    players: [] as OtherPlayer[],
    answers: [] as CommandAnswer[],
    rated: [] as Rated[],
    rest,
  }
  for (const block of blocks) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    const into: unknown[] | null =
      event === 'command'
        ? read.commands
        : event === 'player'
          ? read.players
          : event === 'answer'
            ? read.answers
            : event === 'rated'
              ? read.rated
              : null
    if (!into || !data.length) continue
    try {
      into.push(JSON.parse(data.join('\n')))
    } catch {
      // (Not one this player understands.)
    }
  }
  return read
}

/** How long to wait before opening the line again, after `failures` failures in a row. */
export function retryAfter(failures: number): number {
  return failures ? Math.min(RETRY_MOST_MS, RETRY_MS * 2 ** (failures - 1)) : 0
}

// --- the person's other players, as the line says ---------------------------------------------

let others: OtherPlayer[] = []
const othersListeners = new Set<() => void>()

/** The person's other players of the line's library: the open ones first, then the latest. */
export function otherPlayers(): OtherPlayer[] {
  return others
}

export function subscribeOtherPlayers(listener: () => void): () => void {
  othersListeners.add(listener)
  return () => othersListeners.delete(listener)
}

export function useOtherPlayers(): OtherPlayer[] {
  return useSyncExternalStore(subscribeOtherPlayers, otherPlayers)
}

/** The list with one the line says changed in its place: the open ones first, then the
 * latest. */
export function withPlayer(list: OtherPlayer[], p: OtherPlayer): OtherPlayer[] {
  const next = [...list.filter((x) => x.player !== p.player), p]
  return next.sort((a, b) => Number(b.there) - Number(a.there) || Date.parse(b.reported_at) - Date.parse(a.reported_at))
}

/** When the line last said something of each player (this browser's clock): a playing one's
 * place is counted on from then. */
const heard = new Map<string, number>()
export function heardAt(player: string): number {
  return heard.get(player) ?? 0
}

function setOthers(next: OtherPlayer[]) {
  if (next === others || (!next.length && !others.length)) return
  others = next
  for (const l of othersListeners) l()
}

const ratedListeners = new Set<(rated: Rated) => void>()

/** Hear the tracks the person rates, here or on another of their players or pages. */
export function onRated(listener: (rated: Rated) => void): () => void {
  ratedListeners.add(listener)
  return () => ratedListeners.delete(listener)
}

const answerListeners = new Set<(answer: CommandAnswer) => void>()

/** Hear the answers to what this player tells the others (POST …/players/{player}/commands). */
export function onCommandAnswer(listener: (answer: CommandAnswer) => void): () => void {
  answerListeners.add(listener)
  return () => answerListeners.delete(listener)
}

// --- the line ---------------------------------------------------------------------------------

type Line = { libraryId: number; canStart: boolean; stop: AbortController }
let line: Line | null = null
let chosenLibrary: number | null = null
let failures = 0
let again: ReturnType<typeof setTimeout> | undefined

const wanted = (): number | null => getPlayerState().libraryId ?? chosenLibrary

/** The library the line's for (its players are that library's). */
export function lineLibrary(): number | null {
  return line?.libraryId ?? wanted()
}

function follow() {
  const libraryId = wanted()
  if (line && line.libraryId === libraryId) return
  if (!line && again !== undefined && libraryId !== null) return
  line?.stop.abort()
  line = null
  clearTimeout(again)
  again = undefined
  setOthers([])
  if (libraryId !== null) void listen(libraryId)
}

/** Someone's clicked in a tab whose line said it can't start sound: one that says it can takes
 * its place (the old one closes once the new one's open, so the others don't see it go). */
function clicked() {
  if (!line || line.canStart || !canStartSound()) return
  void listen(line.libraryId, line.stop)
}

async function listen(libraryId: number, replacing: AbortController | null = null) {
  const stop = new AbortController()
  const canStart = canStartSound()
  line = { libraryId, canStart, stop }
  const opened = Date.now()
  try {
    const answer = await openLine(libraryId, canStart, stop.signal)
    if (!answer.ok || !answer.body) throw new Error(`The line wasn't opened (${answer.status}).`)
    failures = 0
    const reader = answer.body.getReader()
    const text = new TextDecoder()
    let rest = ''
    let first = true
    // (The others are said afresh as it opens: their first word replaces the list, so a
    // player chosen in it isn't lost each time the line opens again.)
    let fresh = true
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      if (first) {
        // (Open: the one it replaces goes.)
        first = false
        replacing?.abort()
      }
      const read = readEvents(rest + text.decode(value, { stream: true }))
      rest = read.rest
      if (read.commands.length) told(read.commands, libraryId)
      if (read.players.length) {
        for (const p of read.players) heard.set(p.player, Date.now())
        setOthers(read.players.reduce(withPlayer, fresh ? [] : others))
        fresh = false
      }
      for (const a of read.answers) for (const l of answerListeners) l(a)
      for (const r of read.rated) {
        setItemRating(r.item_key, r.user_rating)
        for (const l of ratedListeners) l(r)
      }
    }
    if (Date.now() - opened < SHORTEST_MS) failures += 1
  } catch {
    if (stop.signal.aborted) return
    failures += 1
  } finally {
    replacing?.abort()
  }
  if (line?.stop !== stop) return
  line = null
  again = setTimeout(() => {
    again = undefined
    follow()
  }, retryAfter(failures))
}

/** The library chosen in the app: the line's, while nothing's loaded here. */
export function setLineLibrary(libraryId: number | null) {
  chosenLibrary = libraryId
  follow()
}

/** Keep the line open while the app is; the returned function lets it go. */
export function followLine(): () => void {
  const unsubscribe = subscribePlayer(follow)
  const events = ['pointerdown', 'keydown'] as const
  for (const e of events) globalThis.addEventListener?.(e, clicked, true)
  follow()
  return () => {
    unsubscribe()
    for (const e of events) globalThis.removeEventListener?.(e, clicked, true)
    line?.stop.abort()
    line = null
    clearTimeout(again)
    again = undefined
    setOthers([])
  }
}
