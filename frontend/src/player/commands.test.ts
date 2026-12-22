import { describe, expect, it } from 'vitest'
import { readEvents, retryAfter } from './commands'
import { playerName } from './playerName'

describe('the line from the server', () => {
  it('reads command events, keeping what is still coming for next time', () => {
    const { commands, rest } = readEvents(
      'retry: 3000\n\n: still here\n\nid: 4\nevent: command\ndata: {"id":4,"command":"pause","by":null,"take_over":true}\n\nid: 5\nevent: comm',
    )
    expect(commands).toEqual([{ id: 4, command: 'pause', by: null, take_over: true }])
    expect(rest).toBe('id: 5\nevent: comm')
    const next = readEvents(`${rest}and\ndata: {"id":5,"command":"stop","by":null,"take_over":false}\n\n`)
    expect(next.commands.map((c) => c.command)).toEqual(['stop'])
    expect(next.rest).toBe('')
  })

  it('leaves out what it does not understand', () => {
    expect(readEvents('event: other\ndata: {}\n\nevent: command\ndata: not json\n\n').commands).toEqual([])
  })

  it('opens again at once after the server closes it, later after each failure, up to a minute', () => {
    expect([0, 1, 2, 3, 6, 10].map(retryAfter)).toEqual([0, 3000, 6000, 12000, 60000, 60000])
  })
})

describe('players, for people', () => {
  it('names each kind', () => {
    expect(playerName('Humpback on Sam’s iPhone')).toBe('Humpback on Sam’s iPhone')
    expect(playerName('Humpback iOS v. 0.4')).toBe('the iPhone app')
    expect(playerName('Firefox · macOS')).toBe('Firefox on macOS')
    expect(playerName('Humpback · Windows')).toBe('the desktop app on Windows')
    expect(playerName(null)).toBe('another player')
  })
})
