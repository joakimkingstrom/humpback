import { describe, expect, it } from 'vitest'
import type { Elsewhere } from '../api/player'
import { elsewhereName, pickElsewhere } from './carryOn'

const phone: Elsewhere = {
  player: 'iphone-1',
  client: 'Humpback iOS v. 0.4',
  playing: true,
  queue_id: 9,
  item_id: 90,
  item_key: 300,
  title: 'Lighthouse',
  artist: 'Saltwater Choir',
  album: 'Low Tide Songs',
  thumb: null,
  position_ms: 84_000,
  duration_ms: 235_000,
  reported_at: '2026-12-22T20:00:00Z',
}
const here = { queueId: null, itemId: null, playedAt: Date.parse('2026-12-22T19:00:00Z'), declined: null }

describe('what another player is on, to carry on with here', () => {
  it('offers the latest, when it played after anything here', () => {
    expect(pickElsewhere([phone], here)).toBe(phone)
    expect(pickElsewhere([], here)).toBeNull()
    expect(pickElsewhere([phone], { ...here, playedAt: Date.parse('2026-12-22T20:05:00Z') })).toBeNull()
  })

  it('not once it’s turned down at that track, nor when it’s on what’s here already', () => {
    expect(pickElsewhere([phone], { ...here, declined: 'iphone-1 9 90' })).toBeNull()
    expect(pickElsewhere([{ ...phone, item_id: 91 }], { ...here, declined: 'iphone-1 9 90' })).not.toBeNull()
    expect(pickElsewhere([phone], { ...here, queueId: 9, itemId: 90 })).toBeNull()
  })

  it('names the other player for people', () => {
    expect(elsewhereName(phone)).toBe('the iPhone app')
    expect(elsewhereName({ client: 'Firefox · macOS' })).toBe('Firefox on macOS')
    expect(elsewhereName({ client: 'Humpback · Windows' })).toBe('the desktop app on Windows')
    expect(elsewhereName({ client: null })).toBe('another player')
  })
})
