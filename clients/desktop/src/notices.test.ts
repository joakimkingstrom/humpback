import { describe, expect, it } from 'vitest'
import type { NowPlaying } from './bridge'
import { NO_NOTICES, nowPlayingFrom, noticeStep, ratedNotice, titleFor } from './notices'
import { starsFor } from './ratings'

const track = (key: string, playing: boolean): NowPlaying => ({
  key,
  title: `Track ${key}`,
  artist: 'Satin Tube',
  album: 'Grate Slowly and See',
  cover: 'https://m.example/cover.jpg',
  playing,
  rating: null,
})
const ON = { track: true, paused: true }

describe('notifications', () => {
  it('show a track once as it starts, and the pause, but not a resume', () => {
    let state = NO_NOTICES
    const step = (now: NowPlaying | null, on = ON) => {
      const [next, notice] = noticeStep(state, now, on)
      state = next
      return notice
    }
    // (Loading: not yet.)
    expect(step(track('1', false))).toBeNull()
    expect(step(track('1', true))).toEqual({
      kind: 'track',
      title: 'Track 1',
      body: 'Satin Tube · Grate Slowly and See',
      cover: 'https://m.example/cover.jpg',
    })
    expect(step(track('1', true))).toBeNull()
    expect(step(track('1', false))).toMatchObject({ kind: 'paused', title: 'Paused', body: 'Track 1 · Satin Tube' })
    expect(step(track('1', true))).toBeNull()
    expect(step(track('2', true))).toMatchObject({ kind: 'track', title: 'Track 2' })
    // Turned off: none, though the track still counts as shown.
    expect(step(track('3', true), { track: false, paused: false })).toBeNull()
    expect(step(track('3', false), { track: false, paused: false })).toBeNull()
    expect(step(track('3', true))).toBeNull()
  })
  it('title the tray with what’s playing', () => {
    expect(titleFor(null)).toBe('Humpback')
    expect(titleFor(track('1', true))).toBe('Track 1 · Satin Tube')
  })
  it('take only what makes sense from the page', () => {
    expect(nowPlayingFrom(null)).toBeNull()
    expect(nowPlayingFrom({ title: 'No key' })).toBeNull()
    expect(nowPlayingFrom({ key: '1', title: 'T', playing: 'yes', rating: 42, artist: 7 })).toEqual({
      key: '1',
      title: 'T',
      artist: null,
      album: null,
      cover: null,
      playing: false,
      rating: null,
    })
  })
  it('take the widget’s parts only as they should be (bridge 7)', () => {
    const sent = { key: '1', title: 'T' }
    expect(
      nowPlayingFrom({
        ...sent,
        time: { position: 30, duration: 210, at: 1000 },
        dj: { on: 'stretch', last: 'stretch', station: 'yes' },
        can: { previous: false },
        upNext: [
          { id: 8, title: 'Pool', artist: 'Paramore', cover: 'https://music.example.com/c' },
          { id: 'nine', title: 'X' },
          { id: 10 },
          { id: 11, title: 'Hard Times' },
          { id: 12, title: 'Fourth' },
        ],
      }),
    ).toMatchObject({
      time: { position: 30, duration: 210, at: 1000 },
      dj: { on: 'stretch', last: 'stretch', station: false },
      can: { previous: false, next: true },
      upNext: [
        { id: 8, title: 'Pool', artist: 'Paramore', cover: 'https://music.example.com/c' },
        { id: 11, title: 'Hard Times', artist: null, cover: null },
        { id: 12, title: 'Fourth', artist: null, cover: null },
      ],
    })
    const odd = nowPlayingFrom({ ...sent, time: { position: -1, duration: 210, at: 1000 }, dj: 'stretch', upNext: 'all' })
    expect([odd?.time, odd?.dj, odd?.upNext]).toEqual([undefined, undefined, undefined])
  })
})

describe('a shortcut’s rating', () => {
  it('says what it rated, and what it had before', () => {
    const now = { ...track('1', true), rating: 9 }
    const stars = { scale: 'half', like: 6 } as const
    expect(ratedNotice(now, 2, stars)).toEqual({
      kind: 'rated',
      title: 'Rated ★',
      body: 'Satin Tube · Track 1\nWas ★★★★½',
      cover: 'https://m.example/cover.jpg',
    })
    expect(ratedNotice({ ...now, rating: 2 }, 2, stars).body).toBe('Satin Tube · Track 1\nAlready ★')
    expect(ratedNotice({ ...now, rating: null, artist: null }, 6, stars).body).toBe('Track 1\nNo rating before')
  })

  it('says liked and disliked to someone who rates with them', () => {
    const thumbs = { scale: 'thumbs', like: 8 } as const
    const now = { ...track('1', true), rating: 3 }
    expect(ratedNotice(now, 8, thumbs)).toMatchObject({ title: 'Liked', body: 'Satin Tube · Track 1\nWas disliked' })
    expect(ratedNotice(now, 2, thumbs)).toMatchObject({ title: 'Disliked', body: 'Satin Tube · Track 1\nAlready disliked' })
  })

  it('hears how the person rates, when Play says', () => {
    const sent = { key: '1', title: 'Track 1', rating: 7 }
    expect(nowPlayingFrom(sent)?.scale).toBeUndefined()
    expect(nowPlayingFrom({ ...sent, scale: 'thumbs', like: 10 })).toMatchObject({ scale: 'thumbs', like: 10 })
    expect(nowPlayingFrom({ ...sent, scale: 'half', like: 7 })).toMatchObject({ scale: 'half', like: 6 })
    expect(nowPlayingFrom({ ...sent, scale: 'tens' })?.scale).toBeUndefined()
  })

  it('writes ratings as stars', () => {
    expect(starsFor(null)).toBeNull()
    expect(starsFor(0)).toBeNull()
    expect(starsFor(1)).toBe('½')
    expect(starsFor(10)).toBe('★★★★★')
  })
})
