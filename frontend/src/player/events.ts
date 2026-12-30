/** Server-sent events, as the lines to the server are read (a player's, and a broadcast's). */

const RETRY_MS = 3_000
const RETRY_MOST_MS = 60_000

/** What's come so far, by event, and what's left of one still coming. */
export function splitEvents(text: string): { events: { event: string; data: string }[]; rest: string } {
  const blocks = text.replace(/\r\n?/g, '\n').split('\n\n')
  const rest = blocks.pop() ?? ''
  const events = blocks.map((block) => {
    let event = 'message'
    const data: string[] = []
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
    }
    return { event, data: data.join('\n') }
  })
  return { events: events.filter((e) => e.data), rest }
}

/** How long to wait before opening a line again, after `failures` failures in a row. */
export function retryAfter(failures: number): number {
  return failures ? Math.min(RETRY_MOST_MS, RETRY_MS * 2 ** (failures - 1)) : 0
}
