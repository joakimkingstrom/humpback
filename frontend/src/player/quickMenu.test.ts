import { expect, it, vi } from 'vitest'
import { closeQuickMenu, holdAction, menuItems, menuProps, setHolding, useOpenMenu, type MenuTarget } from './quickMenu'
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

const album: MenuTarget = { kind: 'album', libraryId: 5, key: 200, title: 'OK Computer', artist: 'Radiohead', artistKey: 100 }
const song: MenuTarget = { kind: 'song', libraryId: 5, key: 300, title: 'Airbag', albumKey: 200, artistKey: 100, songs: [300, 301] }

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
  expect(ids(song, ctx({ playing: true, versions: true, path: '/library/albums/200' }))).toEqual([
    'play',
    'next',
    'queue',
    'radio',
    'versions',
    'artist',
  ])
})

it('lets an admin mark a song as a cover', () => {
  const cover = vi.fn()
  expect(ids(song, ctx({ cover }))).toEqual(['play', 'radio', 'cover', 'album', 'artist'])
  menuItems(song, ctx({ cover }))
    .find((i) => i.id === 'cover')!
    .action()
  expect(cover).toHaveBeenCalled()
})

it('has Info… for an album, a track and an artist, and no Edit tags', () => {
  const info = vi.fn()
  const artist = { kind: 'artist', libraryId: 5, key: 100, title: 'Radiohead' } as const
  for (const t of [album, song, artist]) {
    expect(ids(t, ctx({ info }))).toContain('info')
    expect(ids(t, ctx({ info }))).not.toContain('tags')
  }
  menuItems(artist, ctx({ info }))
    .find((i) => i.id === 'info')!
    .action()
  expect(info).toHaveBeenCalled()
})

it('has an artist’s', () => {
  expect(ids({ kind: 'artist', libraryId: 5, key: 100, title: 'Radiohead' })).toEqual(['play', 'shuffle', 'radio', 'artist'])
})

it('goes where it says', () => {
  const c = ctx()
  menuItems(album, c)
    .find((i) => i.id === 'artist')!
    .action()
  expect(c.go).toHaveBeenCalledWith('/library/artists/100')
})

it('pins and unpins from the menu, when there is a sidebar', () => {
  const togglePin = vi.fn()
  expect(ids(album, ctx({ togglePin }))).toContain('pin')
  expect(menuItems(album, ctx({ togglePin, pinned: true })).find((i) => i.id === 'pin')!.label).toBe('Unpin from the sidebar')
  menuItems(album, ctx({ togglePin }))
    .find((i) => i.id === 'pin')!
    .action()
  expect(togglePin).toHaveBeenCalled()
  // No sidebar: no pin; and songs aren't pinned.
  expect(ids(album)).not.toContain('pin')
})

it('has a playlist’s', () => {
  const playlist: MenuTarget = { kind: 'playlist', libraryId: 5, id: 12, builtKey: 900, title: 'Late night' }
  expect(ids(playlist)).toEqual(['play', 'shuffle', 'playlist'])
  // Not in Plex yet: only its page.
  expect(ids({ ...playlist, builtKey: null })).toEqual(['playlist'])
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
  menuItems(song, ctx({ share }))
    .find((i) => i.id === 'share')!
    .action()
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
  expect(ids({ ...queued, queueItem: 500 } as MenuTarget, ctx({ playing: true, queue: { playingItem: 500 } }))).toEqual([
    'play',
    'radio',
    'album',
    'artist',
  ])
  // A station whose queue can't be changed: nor added again.
  expect(ids(queued, ctx({ playing: true, queue: null }))).toEqual(['play', 'radio', 'album', 'artist'])
})

it('opens on a right click, or on holding it on a touch screen (not on a scroll)', () => {
  vi.useFakeTimers()
  try {
    const open = renderHook(() => useOpenMenu())
    const props = menuProps(() => album)
    const ev = (over: object) =>
      ({
        preventDefault: vi.fn(),
        stopPropagation: vi.fn(),
        clientX: 40,
        clientY: 50,
        pointerType: 'touch',
        nativeEvent: {},
        ...over,
      }) as never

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
  const outside: MenuTarget = { kind: 'outside', libraryId: 5, title: 'Sigur Rós' }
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

it('holds to do what Settings say, or opens the menu when that isn’t one for it', () => {
  const go = vi.fn()
  const at = { x: 1, y: 2 }
  holdAction(song, 'album', go, at)!()
  expect(go).toHaveBeenCalledWith('/library/albums/200')
  holdAction(album, 'artist', go, at)!()
  expect(go).toHaveBeenCalledWith('/library/artists/100')
  const artist: MenuTarget = { kind: 'artist', libraryId: 5, key: 100, title: 'Radiohead' }
  // (An artist isn't played next, nor has an album.)
  expect(holdAction(artist, 'next', go, at)).toBeNull()
  expect(holdAction(artist, 'album', go, at)).toBeNull()
  expect(holdAction(song, 'next', go, at)).toBeTypeOf('function')
})

it('holds with a mouse in Play, and swaps click and hold on what plays', () => {
  vi.useFakeTimers()
  const go = vi.fn()
  try {
    const open = renderHook(() => useOpenMenu())
    const row = document.createElement('li')
    const play = document.createElement('button')
    play.dataset.click = 'play'
    const played = vi.fn()
    play.addEventListener('click', played)
    row.append(play)
    const ev = (over: object) =>
      ({
        preventDefault: vi.fn(),
        stopPropagation: vi.fn(),
        clientX: 40,
        clientY: 50,
        pointerType: 'mouse',
        button: 0,
        nativeEvent: {},
        currentTarget: row,
        target: row,
        ...over,
      }) as never

    // Outside Play a mouse press is only a press.
    const props = menuProps(song)
    act(() => props.onPointerDown(ev({})))
    act(() => vi.advanceTimersByTime(600))
    expect(open.result.current).toBeNull()

    // In Play: a hold goes to the album, with a ring while it's held, and the click after it
    // doesn't count.
    setHolding({ action: 'album', swap: false, ms: 450, go })
    act(() => props.onPointerDown(ev({})))
    expect(document.querySelector('.hold-ring')).not.toBeNull()
    act(() => vi.advanceTimersByTime(460))
    expect(go).toHaveBeenCalledWith('/library/albums/200')
    expect(document.querySelector('.hold-ring')).toBeNull()
    const after = ev({})
    props.onClickCapture(after)
    expect((after as { preventDefault: () => void }).preventDefault).toHaveBeenCalled()

    // Swapped: a click on what plays goes to the album, and holding it plays.
    go.mockClear()
    setHolding({ action: 'album', swap: true, ms: 450, go })
    const click = ev({ target: play })
    props.onClickCapture(click)
    expect((click as { preventDefault: () => void }).preventDefault).toHaveBeenCalled()
    expect(go).toHaveBeenCalledWith('/library/albums/200')
    act(() => props.onPointerDown(ev({ target: play })))
    act(() => vi.advanceTimersByTime(460))
    expect(played).toHaveBeenCalledTimes(1)
    // (A click elsewhere on the row is its own.)
    const elsewhere = ev({})
    props.onClickCapture(ev({ pointerType: 'mouse' }))
    props.onClickCapture(elsewhere)
    expect((elsewhere as { preventDefault: () => void }).preventDefault).not.toHaveBeenCalled()

    // Play next swapped with nothing playing: a click still plays.
    setHolding({ action: 'next', swap: true, ms: 450, go })
    const first = ev({ target: play })
    props.onClickCapture(first)
    expect((first as { preventDefault: () => void }).preventDefault).not.toHaveBeenCalled()
  } finally {
    setHolding(null)
    vi.useRealTimers()
  }
})

it('holds as long as Settings say, and says what it did', async () => {
  vi.useFakeTimers()
  const go = vi.fn()
  const { getPlayerState } = await import('./engine')
  try {
    setHolding({ action: 'artist', swap: false, ms: 1000, go })
    const row = document.createElement('li')
    const props = menuProps(song)
    const ev = {
      preventDefault: vi.fn(),
      stopPropagation: vi.fn(),
      clientX: 1,
      clientY: 1,
      pointerType: 'mouse',
      button: 0,
      nativeEvent: {},
      currentTarget: row,
      target: row,
    } as never
    act(() => props.onPointerDown(ev))
    act(() => vi.advanceTimersByTime(600))
    expect(go).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(450))
    expect(go).toHaveBeenCalledWith('/library/artists/100')
    // (A note: the song has no artist's name here, so "the artist".)
    expect(getPlayerState().note).toBe('Going to the artist')
    holdAction({ ...song, album: 'OK Computer' }, 'album', go, { x: 0, y: 0 })!()
    expect(getPlayerState().note).toBe('Going to OK Computer')
  } finally {
    setHolding(null)
    vi.useRealTimers()
  }
})

it('has a collection’s, and adds to one outside Play', () => {
  const collection: MenuTarget = { kind: 'collection', libraryId: 5, key: 7, title: 'Rainy days' }
  expect(ids(collection)).toEqual(['play', 'shuffle', 'collection'])
  expect(ids(collection, ctx({ path: '/library/collections/7' }))).toEqual(['play', 'shuffle'])
  const collect = vi.fn()
  const artist: MenuTarget = { kind: 'artist', libraryId: 5, key: 100, title: 'Radiohead' }
  for (const t of [album, song, artist]) {
    expect(ids(t, ctx({ collect }))).toContain('collect')
    expect(ids(t)).not.toContain('collect')
  }
  expect(menuItems(album, ctx({ collect })).find((i) => i.id === 'collect')!.more).toBe(true)
})

it('has Play on… after Play and Shuffle, when another of your players is open', () => {
  const playOn = vi.fn()
  expect(ids(album, ctx({ playOn }))).toEqual(['play', 'shuffle', 'playon', 'radio', 'artist', 'album'])
  expect(ids(song, ctx({ playOn })).slice(0, 2)).toEqual(['play', 'playon'])
  const item = menuItems(album, ctx({ playOn })).find((i) => i.id === 'playon')!
  expect([item.label, item.more]).toEqual(['Play on…', true])
  void item.action()
  expect(playOn).toHaveBeenCalled()
})
