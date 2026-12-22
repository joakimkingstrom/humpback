import { openCommands, type PlayerCommand } from '../api/player'
import { getPlayerState, subscribePlayer, told } from './engine'

/**
 * The line down which this player is told what to do by another of yours (pause; stop, once
 * another has carried on with the queue): server-sent events, open while something's loaded
 * here. When it drops it's opened again, at once after the server closes it (every ten
 * minutes), and after a few seconds when it fails (or closes at once), longer each time, up to
 * a minute. What it's
 * told while the line is down comes in the timeline's answer instead (engine.ts).
 */

const RETRY_MS = 3_000
const SHORTEST_MS = 5_000 // a line closed sooner than this counts as failing
const RETRY_MOST_MS = 60_000

/** The `command` events in what's come down the line so far, and what's left of an event
 * still coming. */
export function readEvents(text: string): { commands: PlayerCommand[]; rest: string } {
  const blocks = text.replace(/\r\n?/g, '\n').split('\n\n')
  const rest = blocks.pop() ?? ''
  const commands: PlayerCommand[] = []
  for (const block of blocks) {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    if (event !== 'command' || !data.length) continue
    try {
      commands.push(JSON.parse(data.join('\n')) as PlayerCommand)
    } catch {
      // (Not one this player understands.)
    }
  }
  return { commands, rest }
}

/** How long to wait before opening the line again, after `failures` failures in a row. */
export function retryAfter(failures: number): number {
  return failures ? Math.min(RETRY_MOST_MS, RETRY_MS * 2 ** (failures - 1)) : 0
}

let line: { libraryId: number; stop: AbortController } | null = null
let failures = 0
let again: ReturnType<typeof setTimeout> | undefined

const wanted = (): number | null => {
  const s = getPlayerState()
  return s.libraryId !== null && s.items.length ? s.libraryId : null
}

function follow() {
  const libraryId = wanted()
  if (line && line.libraryId === libraryId) return
  if (!line && again !== undefined && libraryId !== null) return
  line?.stop.abort()
  line = null
  clearTimeout(again)
  again = undefined
  if (libraryId !== null) void listen(libraryId)
}

async function listen(libraryId: number) {
  const stop = new AbortController()
  line = { libraryId, stop }
  const opened = Date.now()
  try {
    const answer = await openCommands(libraryId, stop.signal)
    if (!answer.ok || !answer.body) throw new Error(`The line wasn't opened (${answer.status}).`)
    failures = 0
    const reader = answer.body.getReader()
    const text = new TextDecoder()
    let rest = ''
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      const read = readEvents(rest + text.decode(value, { stream: true }))
      rest = read.rest
      if (read.commands.length) told(read.commands)
    }
    if (Date.now() - opened < SHORTEST_MS) failures += 1
  } catch {
    if (stop.signal.aborted) return
    failures += 1
  }
  if (line?.stop !== stop) return
  line = null
  again = setTimeout(() => {
    again = undefined
    follow()
  }, retryAfter(failures))
}

/** Keep the line open while something's loaded here; the returned function lets it go. */
export function followCommands(): () => void {
  const unsubscribe = subscribePlayer(follow)
  follow()
  return () => {
    unsubscribe()
    line?.stop.abort()
    line = null
    clearTimeout(again)
    again = undefined
  }
}
