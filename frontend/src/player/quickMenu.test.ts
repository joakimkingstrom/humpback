import { expect, it, vi } from 'vitest'
import { closeQuickMenu, menuItems, menuProps, useOpenMenu, type MenuTarget } from './quickMenu'
import { act, renderHook } from '@testing-library/react'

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

it('pins and unpins from the menu, when there is a sidebar', () => {
  const togglePin = vi.fn()
  expect(ids(album, ctx({ togglePin }))).toContain('pin')
  expect(menuItems(album, ctx({ togglePin, pinned: true })).find((i) => i.id === 'pin')!.label).toBe('Unpin from the sidebar')
  menuItems(album, ctx({ togglePin })).find((i) => i.id === 'pin')!.action()
  expect(togglePin).toHaveBeenCalled()
  // No sidebar: no pin; and songs aren't pinned.
  expect(ids(album)).not.toContain('pin')
})

it('has a playlist’s', () => {
  const playlist: MenuTarget = { kind: 'playlist', serverId: 5, id: 12, plexKey: 900, title: 'Late night' }
  expect(ids(playlist)).toEqual(['play', 'shuffle', 'playlist'])
  // Not in Plex yet: only its page.
  expect(ids({ ...playlist, plexKey: null })).toEqual(['playlist'])
  // Public links on: make a mix tape of it, or burn a CD.
  const mix = vi.fn()
  const items = menuItems(playlist, ctx({ mix }))
  expect(items.map((i) => i.id)).toEqual(['play', 'shuffle', 'playlist', 'tape', 'cd'])
  void items.find((i) => i.id === 'cd')!.action()
  expect(mix).toHaveBeenCalledWith('cd')
})

it('offers a public link for an album or a song when links are on', () => {
  const share = vi.fn()
  expect(ids(album, ctx({ share }))).toContain('share')
  expect(ids(song, ctx({ share }))).toContain('share')
  expect(ids(album)).not.toContain('share')
  menuItems(song, ctx({ share })).find((i) => i.id === 'share')!.action()
  expect(share).toHaveBeenCalled()
})

it('previews a song from its menu (Play has no preview button on its rows), and stops it', () => {
  const preview = vi.fn()
  const items = menuItems(song, ctx({ preview }))
  expect(items.find((i) => i.id === 'preview')?.label).toBe('Play a preview')
  void items.find((i) => i.id === 'preview')!.action()
  expect(preview).toHaveBeenCalled()
  expect(menuItems(song, ctx({ preview, previewing: true })).find((i) => i.id === 'preview')?.label).toBe('Stop the preview')
  expect(ids(album, ctx({ preview }))).not.toContain('preview')
})

it('a song in the queue: moved up to play next, or taken out (not the one playing; not on a radio)', () => {
  const queued: MenuTarget = { ...song, queueItem: 503 } as MenuTarget
  expect(ids(queued, ctx({ playing: true, queue: { playingItem: 500 } }))).toEqual(['play', 'next', 'remove', 'radio', 'album', 'artist'])
  // The one playing: neither.
  expect(ids({ ...queued, queueItem: 500 } as MenuTarget, ctx({ playing: true, queue: { playingItem: 500 } }))).toEqual(['play', 'radio', 'album', 'artist'])
  // A station whose queue can't be changed: nor added again.
  expect(ids(queued, ctx({ playing: true, queue: null }))).toEqual(['play', 'radio', 'album', 'artist'])
})

it('opens on a right click, or on holding it on a touch screen (not on a scroll)', () => {
  vi.useFakeTimers()
  try {
    const open = renderHook(() => useOpenMenu())
    const props = menuProps(() => album)
    const ev = (over: object) => ({ preventDefault: vi.fn(), stopPropagation: vi.fn(), clientX: 40, clientY: 50, pointerType: 'touch', ...over }) as never

    act(() => props.onContextMenu(ev({})))
    expect(open.result.current).toMatchObject({ target: album, x: 40, y: 50 })
    act(() => closeQuickMenu())

    // A hold: open after a moment; the click that ends it doesn't also open the album.
    act(() => props.onPointerDown(ev({})))
    act(() => vi.advanceTimersByTime(460))
    expect(open.result.current?.target).toBe(album)
    const click = ev({})
    props.onClickCapture(click)
    expect((click as { preventDefault: () => void }).preventDefault).toHaveBeenCalled()
    act(() => closeQuickMenu())

    // A scroll that starts on it isn't a hold; nor is a mouse press.
    act(() => props.onPointerDown(ev({})))
    props.onPointerMove(ev({ clientY: 90 }))
    act(() => props.onPointerDown(ev({ pointerType: 'mouse' })))
    act(() => vi.advanceTimersByTime(600))
    expect(open.result.current).toBeNull()
    const plain = ev({})
    props.onClickCapture(plain)
    expect((plain as { preventDefault: () => void }).preventDefault).not.toHaveBeenCalled()
  } finally {
    vi.useRealTimers()
  }
})

it('offers an artist not in the library to Lidarr (or Requests), Last.fm and gigs', () => {
  const outside: MenuTarget = { kind: 'outside', serverId: 5, title: 'Sigur Rós' }
  expect(ids(outside)).toEqual(['lastfm', 'gigs'])
  expect(ids(outside, ctx({ request: true }))).toEqual(['request', 'lastfm', 'gigs'])
  const lidarr = vi.fn()
  expect(ids(outside, ctx({ lidarr, request: true }))).toEqual(['lidarr', 'lastfm', 'gigs'])
  const go = vi.fn()
  menuItems(outside, ctx({ go, request: true }))[0].action()
  expect(go).toHaveBeenCalledWith('/library/requests?q=Sigur%20R%C3%B3s')
  const opened = vi.spyOn(window, 'open').mockReturnValue(null)
  menuItems(outside, ctx())[0].action()
  expect(opened).toHaveBeenCalledWith('https://www.last.fm/music/Sigur+R%C3%B3s', '_blank', 'noopener')
  opened.mockRestore()
})
