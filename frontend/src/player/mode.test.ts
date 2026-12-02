import { beforeEach, expect, it } from 'vitest'
import { explorePath, isPlayPath, isShared, leavePlay, modeFor } from './mode'

beforeEach(() => localStorage.clear())

it("knows Play's pages, the shared ones, and the rest", () => {
  expect(isPlayPath('/play')).toBe(true)
  expect(isPlayPath('/play/radios')).toBe(true)
  expect(isPlayPath('/playlists')).toBe(false)
  expect(isShared('/library/albums')).toBe(true)
  expect(isShared('/library/albums/12')).toBe(true)
  expect(isShared('/library/artists/7')).toBe(true)
  expect(isShared('/library/playlists')).toBe(true)
  expect(isShared('/library/playlists/3/songs')).toBe(true)
  expect(isShared('/library/stats')).toBe(false)
  expect(isShared('/settings/player')).toBe(true)
  expect(isShared('/profile')).toBe(true)

  // Album and artist pages show in the mode you're in; the rest are Explore's.
  expect(modeFor('/library/albums/12')).toBe('explore')
  localStorage.setItem('plekstender-play-mode', '1')
  expect(modeFor('/library/albums/12')).toBe('play')
  expect(modeFor('/gigs')).toBe('explore')
  leavePlay()
  expect(modeFor('/library/albums/12')).toBe('explore')
})

it('goes back to the last page in Explore', () => {
  expect(explorePath()).toBe('/')
  localStorage.setItem('plekstender-explore-path', '/gigs/been-to')
  expect(explorePath()).toBe('/gigs/been-to')
  localStorage.setItem('plekstender-explore-path', '/play/radios')
  expect(explorePath()).toBe('/')
})
