import { describe, expect, it } from 'vitest'
import type { NowPlaying } from './bridge'
import { NO_NOTICES, nowPlayingFrom, noticeStep, titleFor } from './notices'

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
    expect(titleFor(null)).toBe('Plekstender')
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
})
