import { describe, expect, it } from 'vitest'
import type { NowPlaying } from './bridge'
import { commandFromRequest, linkCommand, REQUEST_STALE, widgetCoverUrl, widgetState } from './widget'

const NOW: NowPlaying = {
  key: '7',
  title: 'Still into You',
  artist: 'Paramore',
  album: 'Paramore',
  cover: 'https://music.example.com/api/libraries/1/image?path=%2Fa&size=256',
  playing: true,
  rating: 7,
}

describe('the Mac widget', () => {
  it('reads what’s playing, with what an older Play doesn’t say filled in', () => {
    expect(widgetState(NOW, { cover: 'cover.jpg', upNext: [] })).toEqual({
      key: '7',
      title: 'Still into You',
      artist: 'Paramore',
      album: 'Paramore',
      playing: true,
      rating: 7,
      scale: 'whole',
      like: 6,
      cover: 'cover.jpg',
      time: null,
      dj: null,
      can: { previous: true, next: true },
      upNext: [],
    })
    const full: NowPlaying = {
      ...NOW,
      scale: 'thumbs',
      like: 8,
      time: { position: 30, duration: 210, at: 1000 },
      dj: { on: null, last: 'bridge', station: false },
      can: { previous: false, next: true },
      upNext: [
        { id: 8, title: 'Pool', artist: 'Paramore', cover: 'https://music.example.com/8' },
        { id: 9, title: 'Fake Happy', artist: 'Paramore', cover: null },
      ],
    }
    expect(widgetState(full, { cover: null, upNext: ['next-0.jpg'] })).toMatchObject({
      scale: 'thumbs',
      like: 8,
      cover: null,
      time: full.time,
      dj: full.dj,
      can: full.can,
      upNext: [
        { id: 8, title: 'Pool', artist: 'Paramore', cover: 'next-0.jpg' },
        { id: 9, title: 'Fake Happy', artist: 'Paramore', cover: null },
      ],
    })
  })

  it('asks for the cover at its size', () => {
    expect(widgetCoverUrl(NOW.cover!)).toBe('https://music.example.com/api/libraries/1/image?path=%2Fa&size=728')
    expect(widgetCoverUrl(NOW.cover!, 64)).toBe('https://music.example.com/api/libraries/1/image?path=%2Fa&size=64')
    expect(widgetCoverUrl('https://music.example.com/cover.jpg')).toBe('https://music.example.com/cover.jpg')
    expect(widgetCoverUrl('not an address')).toBe('not an address')
  })

  it('turns what a button asked into a command for Play', () => {
    const at = 50_000
    const ask = (what: Record<string, unknown>) => commandFromRequest({ at, ...what }, at + 100)
    expect(ask({ do: 'play-pause' })).toEqual({ kind: 'play-pause' })
    expect(ask({ do: 'next' })).toEqual({ kind: 'next' })
    expect(ask({ do: 'previous' })).toEqual({ kind: 'previous' })
    expect(ask({ do: 'moar' })).toEqual({ kind: 'moar' })
    expect(ask({ do: 'now-playing' })).toEqual({ kind: 'now-playing' })
    expect(ask({ do: 'rate', rating: 8 })).toEqual({ kind: 'rate', stars: 4, rating: 8 })
    expect(ask({ do: 'rate', rating: 2 })).toEqual({ kind: 'rate', stars: 1, rating: 2 })
    expect(ask({ do: 'dj', dj: null })).toEqual({ kind: 'dj', dj: null })
    expect(ask({ do: 'dj', dj: 'stretch' })).toEqual({ kind: 'dj', dj: 'stretch' })
    expect(ask({ do: 'play-item', id: 9 })).toEqual({ kind: 'play-item', id: 9 })
  })

  it('lets go of nonsense, and of requests asked too long ago', () => {
    const at = 50_000
    const ask = (what: Record<string, unknown>) => commandFromRequest({ at, ...what }, at + 100)
    expect(commandFromRequest(null)).toBeNull()
    expect(commandFromRequest({ do: 'next' })).toBeNull()
    expect(commandFromRequest({ do: 'next', at }, at + REQUEST_STALE + 1)).toBeNull()
    expect(ask({ do: 'reload' })).toBeNull()
    expect(ask({ do: 'rate', rating: 11 })).toBeNull()
    expect(ask({ do: 'rate', rating: 3.5 })).toBeNull()
    expect(ask({ do: 'dj', dj: 'Robert"); drop' })).toBeNull()
    expect(ask({ do: 'dj' })).toBeNull()
    expect(ask({ do: 'play-item', id: -1 })).toBeNull()
    expect(ask({ do: 'play-item', id: '9' })).toBeNull()
  })

  it('follows its links', () => {
    expect(linkCommand('humpback://now-playing')).toEqual({ kind: 'now-playing' })
    expect(linkCommand('humpback://open')).toBeNull()
    expect(linkCommand('https://now-playing')).toBeNull()
    expect(linkCommand('nonsense')).toBeNull()
  })
})
