import { beforeEach, expect, it } from 'vitest'
import { enterPlay, explorePath, isPlayPath, isShared, leavePlay, modeFor } from './mode'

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
  expect(isShared('/server')).toBe(true)

  // Album and artist pages show in the mode you're in; the rest are Explore's.
  expect(modeFor('/library/albums/12')).toBe('explore')
  localStorage.setItem('humpback-play-mode', '1')
  expect(modeFor('/library/albums/12')).toBe('play')
  expect(modeFor('/gigs')).toBe('explore')
  leavePlay()
  expect(modeFor('/library/albums/12')).toBe('explore')
})

it('goes back to the last page in Explore', () => {
  expect(explorePath()).toBe('/')
  localStorage.setItem('humpback-explore-path', '/gigs/been-to')
  expect(explorePath()).toBe('/gigs/been-to')
  localStorage.setItem('humpback-explore-path', '/play/radios')
  expect(explorePath()).toBe('/')
})

it('goes back to the last page in Play, shown in Play', () => {
  expect(enterPlay()).toBe('/play')
  localStorage.setItem('humpback-play-path', '/play/radios')
  expect(enterPlay()).toBe('/play/radios')
  // A shared page: shown in Play when it's opened from there.
  localStorage.setItem('humpback-play-path', '/library/albums/12?view=list')
  leavePlay()
  expect(enterPlay()).toBe('/library/albums/12?view=list')
  expect(modeFor('/library/albums/12')).toBe('play')
  // Never an Explore-only page.
  localStorage.setItem('humpback-play-path', '/gigs')
  expect(enterPlay()).toBe('/play')
})
