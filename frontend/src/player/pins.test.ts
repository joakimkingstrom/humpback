import { expect, it } from 'vitest'
import { MOST_PINS, pinFor, togglePinIn, type Pin } from './pins'

const album: Pin = { kind: 'album', key: '200', title: 'OK Computer', subtitle: 'Radiohead', thumb: null }

it('pins what a menu is for (not songs)', () => {
  expect(pinFor({ kind: 'album', serverId: 1, key: 200, title: 'OK Computer', artist: 'Radiohead' })).toEqual(album)
  expect(pinFor({ kind: 'station', serverId: 1, station: '/library/sections/3/stations/1', title: 'Library Radio' })).toMatchObject({
    kind: 'station',
    key: '/library/sections/3/stations/1',
  })
  expect(pinFor({ kind: 'playlist', serverId: 1, id: 12, plexKey: 900, title: 'Late night' })).toMatchObject({
    kind: 'playlist',
    key: '12',
  })
  expect(pinFor({ kind: 'song', serverId: 1, key: 300, title: 'Airbag' })).toBeNull()
})

it('pins at the end, unpins, and keeps the newest', () => {
  const artist: Pin = { kind: 'artist', key: '100', title: 'Radiohead', subtitle: 'Artist', thumb: null }
  expect(togglePinIn([album], artist)).toEqual([album, artist])
  expect(togglePinIn([album, artist], { ...album, title: 'renamed' })).toEqual([artist])
  const many = Array.from({ length: MOST_PINS }, (_, i): Pin => ({ ...album, key: String(i) }))
  const more = togglePinIn(many, artist)
  expect(more).toHaveLength(MOST_PINS)
  expect(more[0].key).toBe('1')
  expect(more.at(-1)).toEqual(artist)
})
