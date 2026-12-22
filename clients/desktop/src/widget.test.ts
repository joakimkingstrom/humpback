import { describe, expect, it } from 'vitest'
import { commandFromRequest, widgetState } from './widget'

describe('the Mac widget', () => {
  it('is told what is playing, with the cover it was given', () => {
    const now = {
      key: 'q1',
      title: 'Monday Evening',
      artist: 'Satin Tube',
      album: 'Grate Slowly and See',
      cover: 'https://x/c',
      playing: true,
      rating: 7,
    }
    expect(widgetState(now, 'cover.jpg')).toEqual({
      key: 'q1',
      title: 'Monday Evening',
      artist: 'Satin Tube',
      album: 'Grate Slowly and See',
      playing: true,
      rating: 7,
      cover: 'cover.jpg',
    })
  })

  it("turns its buttons' requests into Play's commands", () => {
    expect(commandFromRequest({ do: 'play-pause' })).toEqual({ kind: 'play-pause' })
    expect(commandFromRequest({ do: 'next', at: '2026-12-22T10:00:00Z' })).toEqual({ kind: 'next' })
    expect(commandFromRequest({ do: 'previous' })).toEqual({ kind: 'previous' })
    expect(commandFromRequest({ do: 'moar' })).toEqual({ kind: 'moar' })
    expect(commandFromRequest({ do: 'rate-4' })).toEqual({ kind: 'rate', stars: 4 })
  })

  it('ignores anything else', () => {
    for (const sent of [null, 'next', {}, { do: 'reload' }, { do: 'rate-6' }, { do: 'rate-0' }, { do: 3 }]) {
      expect(commandFromRequest(sent)).toBeNull()
    }
  })
})
