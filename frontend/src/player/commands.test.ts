import { describe, expect, it } from 'vitest'
import type { OtherPlayer } from '../api/player'
import { readEvents, withPlayer } from './commands'
import { retryAfter } from './events'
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

  it('reads the tracks the person rated, here or elsewhere', () => {
    const { rated, commands } = readEvents(
      'event: rated\ndata: {"item_key": 41, "user_rating": 8.0}\n\nevent: rated\ndata: {"item_key": 41, "user_rating": null}\n\n',
    )
    expect(commands).toEqual([])
    expect(rated).toEqual([
      { item_key: 41, user_rating: 8 },
      { item_key: 41, user_rating: null },
    ])
  })

  it('reads the other players and the answers', () => {
    const { players, answers, commands } = readEvents(
      'event: player\ndata: {"player":"iphone-1","there":true}\n\nevent: answer\ndata: {"id":3,"player":"iphone-1","command":"next","failed":null}\n\n',
    )
    expect(commands).toEqual([])
    expect(players.map((p) => p.player)).toEqual(['iphone-1'])
    expect(answers).toEqual([{ id: 3, player: 'iphone-1', command: 'next', failed: null }])
  })

  it('keeps one of each player, the open ones first, then the latest', () => {
    const p = (player: string, there: boolean, at: string) => ({ player, there, reported_at: at }) as OtherPlayer
    let list = [p('mac', false, '2026-12-24T09:00:00Z'), p('phone', true, '2026-12-24T08:00:00Z')].reduce(withPlayer, [] as OtherPlayer[])
    expect(list.map((x) => x.player)).toEqual(['phone', 'mac'])
    list = withPlayer(list, p('tab', false, '2026-12-24T10:00:00Z'))
    expect(list.map((x) => x.player)).toEqual(['phone', 'tab', 'mac'])
    // (The phone's line closed: it's no longer first.)
    list = withPlayer(list, p('phone', false, '2026-12-24T08:00:00Z'))
    expect(list.map((x) => x.player)).toEqual(['tab', 'mac', 'phone'])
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
