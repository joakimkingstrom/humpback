import { expect, it, vi } from 'vitest'
import { menuItems, type MenuTarget } from './quickMenu'

const ctx = (over: Partial<Parameters<typeof menuItems>[1]> = {}) => ({
  playing: false,
  path: '/play',
  versions: false,
  go: vi.fn(),
  showVersions: vi.fn(),
  ...over,
})
const ids = (t: MenuTarget, c = ctx()) => menuItems(t, c).map((i) => i.id)

const album: MenuTarget = { kind: 'album', serverId: 5, key: 200, title: 'OK Computer', artist: 'Radiohead', artistKey: 100 }
const song: MenuTarget = { kind: 'song', serverId: 5, key: 300, title: 'Airbag', albumKey: 200, artistKey: 100, songs: [300, 301] }

it('has only what applies to an album', () => {
  expect(ids(album)).toEqual(['play', 'shuffle', 'radio', 'artist', 'album'])
  // Something playing: play next and add to the queue too.
  expect(ids(album, ctx({ playing: true }))).toEqual(['play', 'shuffle', 'next', 'queue', 'radio', 'artist', 'album'])
  // On the album's page: no "go to the album"; on the artist's: no "go to the artist".
  expect(ids(album, ctx({ path: '/library/albums/200' }))).not.toContain('album')
  expect(ids(album, ctx({ path: '/library/artists/100' }))).not.toContain('artist')
})

it('has a song’s, with its versions only when there are some', () => {
  expect(ids(song)).toEqual(['play', 'radio', 'album', 'artist'])
  expect(ids(song, ctx({ playing: true, versions: true, path: '/library/albums/200' }))).toEqual(['play', 'next', 'queue', 'radio', 'versions', 'artist'])
})

it('has an artist’s and a radio’s', () => {
  expect(ids({ kind: 'artist', serverId: 5, key: 100, title: 'Radiohead' })).toEqual(['play', 'shuffle', 'radio', 'artist'])
  expect(ids({ kind: 'station', serverId: 5, station: '/library/sections/3/stations/1', title: 'Library Radio' })).toEqual(['play'])
})

it('goes where it says', () => {
  const c = ctx()
  menuItems(album, c).find((i) => i.id === 'artist')!.action()
  expect(c.go).toHaveBeenCalledWith('/library/artists/100')
})
