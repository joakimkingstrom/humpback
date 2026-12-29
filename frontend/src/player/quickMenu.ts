import { useSyncExternalStore, type MouseEvent as ReactMouseEvent, type PointerEvent as ReactPointerEvent } from 'react'
import { api, errorMessage, unwrap } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import type { RadioStation } from '../api/radio'
import { canEditQueue, showError, showNote } from './engine'
import { getShownPlayer, moveQueueItem, queueSongs, removeWithUndo, start, startItemRadio, startStation } from './playingOn'

/**
 * The quick-actions menu (as in the Play mockup): what you can do with an album, a song, an
 * artist or a radio, with only what applies. Opened by the "…" on a cover or a song (1-tap),
 * by a click on it (2-tap: the choice is the second tap), or by a right click either way.
 */

export type MenuTarget =
  | {
      kind: 'album'
      libraryId: number
      key: number
      title: string
      artist?: string | null
      artistKey?: number | null
      thumb?: string | null
    }
  | {
      kind: 'song'
      libraryId: number
      key: number
      title: string
      artist?: string | null
      album?: string | null
      albumKey?: number | null
      artistKey?: number | null
      thumb?: string | null
      /** The list it's in (an album's songs): Play plays from here. */
      songs?: number[]
      /** How Play plays it, when its list plays its own way (Tracks: the whole list). */
      play?: () => void
      /** It's in the queue (this item there): moved up or taken out rather than added again. */
      queueItem?: number
    }
  | { kind: 'artist'; libraryId: number; key: number; title: string; thumb?: string | null }
  /** One of Humpback's playlists (`id`), played as the playlist it's built into (`builtKey`). */
  // (id: ours; null: one of the person's other playlists, by its key.)
  | { kind: 'playlist'; libraryId: number; id: number | null; builtKey: number | null; title: string; thumb?: string | null }
  /** A collection: albums, artists or tracks of the library picked by hand. */
  | { kind: 'collection'; libraryId: number; key: number; title: string; thumb?: string | null }
  /** One of your stations (Humpback's own radio). */
  | { kind: 'radio'; libraryId: number; station: RadioStation; title: string }
  /** An artist who isn't in the library (a similar one): to add, look up, or find gigs of. */
  | { kind: 'outside'; libraryId: number; title: string }

export type Open = { target: MenuTarget; x: number; y: number }
let open: Open | null = null
const listeners = new Set<() => void>()
const set = (next: Open | null) => {
  open = next
  listeners.forEach((l) => l())
}

/** Open the menu for `target`, at the pointer (a right click) or under an element. */
export function openQuickMenu(target: MenuTarget, at: { x: number; y: number } | Element) {
  if (at instanceof Element) {
    const r = at.getBoundingClientRect()
    set({ target, x: r.left, y: r.bottom + 4 })
  } else set({ target, ...at })
}

export function closeQuickMenu() {
  set(null)
}

/** How long a press is held, unless Settings → Play says otherwise (as long presses
 * elsewhere). */
const HOLD_MS = 450

/** What holding something in Play does (Settings → Play). */
export type HoldAction = 'next' | 'queue' | 'menu' | 'artist' | 'album'
type Holding = { action: HoldAction; swap: boolean; ms: number; go: (to: string) => void }
let holding: Holding | null = null
/** Play's click and hold (set by the layout); null outside Play, where only a touch hold
 * does anything (it opens the menu). */
export function setHolding(next: Holding | null) {
  holding = next
}

/** How long a hold is (ms): Settings → Play's, in Play. */
const holdMs = () => holding?.ms ?? HOLD_MS

const playingOn = (libraryId: number) => {
  const p = getShownPlayer()
  return p.status !== 'idle' && p.libraryId === libraryId
}

/**
 * What a hold does to `t` (the action chosen), or null when that action isn't one for it (a
 * radio, an artist to play next): the menu then. Playing next or adding with nothing playing
 * plays it.
 */
export function holdAction(
  t: MenuTarget,
  action: HoldAction,
  go: (to: string) => void,
  at: { x: number; y: number },
): (() => void | Promise<void>) | null {
  if (action === 'menu') return () => openQuickMenu(t, at)
  // (Each says what it did, in a note.)
  if (action === 'artist') {
    const key = t.kind === 'artist' ? t.key : t.kind === 'album' || t.kind === 'song' ? t.artistKey : null
    const name = t.kind === 'artist' ? t.title : t.kind === 'album' || t.kind === 'song' ? t.artist : null
    return key
      ? () => {
          go(`/library/artists/${key}`)
          showNote(name ? `Going to ${name}` : 'Going to the artist')
        }
      : null
  }
  if (action === 'album') {
    const key = t.kind === 'album' ? t.key : t.kind === 'song' ? t.albumKey : null
    const name = t.kind === 'album' ? t.title : t.kind === 'song' ? t.album : null
    return key
      ? () => {
          go(`/library/albums/${key}`)
          showNote(name ? `Going to ${name}` : 'Going to the album')
        }
      : null
  }
  const said = (title: string) =>
    showNote(!playingOn(t.libraryId) ? `Playing: ${title}` : action === 'next' ? `Next: ${title}` : `Added to the queue: ${title}`)
  if (t.kind === 'song' && t.queueItem !== undefined) {
    // (In the queue already: moved up to play next.)
    const p = getShownPlayer()
    const now = p.items[p.index]
    if (action !== 'next' || !now || t.queueItem === now.item_id || !canEditQueue(p)) return null
    const item = t.queueItem
    return () =>
      moveQueueItem(item, now.item_id)
        .then(() => said(t.title))
        .catch((error) => showError(errorMessage(error)))
  }
  const where = action === 'next' ? 'next' : 'end'
  if (t.kind === 'song')
    return async () => {
      said(t.title)
      await queueSongs(t.libraryId, [t.key], where)
    }
  if (t.kind === 'album')
    return async () => {
      said(t.title)
      await queueSongs(t.libraryId, await albumSongs(t.libraryId, t.key), where, t.title)
    }
  return null
}

// --- the ring that fills while something's held -----------------------------------------------

let ring: HTMLElement | null = null
function ringAt(x: number, y: number, touch: boolean) {
  ringOff()
  const el = document.createElement('div')
  el.className = 'hold-ring'
  el.setAttribute('aria-hidden', 'true')
  // (Above a finger, which would hide it.)
  el.style.left = `${x}px`
  el.style.top = `${touch ? y - 56 : y}px`
  el.style.setProperty('--hold-ms', `${holdMs()}ms`)
  el.innerHTML =
    '<svg viewBox="0 0 40 40"><circle class="hold-ring-track" cx="20" cy="20" r="15" /><circle class="hold-ring-fill" cx="20" cy="20" r="15" pathLength="100" /></svg>'
  document.body.append(el)
  ring = el
}
function ringOff() {
  ring?.remove()
  ring = null
}

let hold: { timer: number; x: number; y: number } | null = null
let held = false
// (A click Humpback makes itself on a swapped play: it plays.)
let passing = false
const letGo = () => {
  if (hold) window.clearTimeout(hold.timer)
  hold = null
  ringOff()
}
type Marked = { holdTaken?: boolean }

/** In swap mode, the thing in `el` that plays on a click (where the press or click was). */
const playerIn = (el: Element, at: EventTarget | null) => {
  const found = at instanceof Element ? at.closest<HTMLElement>('[data-click="play"]') : null
  return found && el.contains(found) ? found : null
}

/**
 * Props for anything in Play that's an artist, an album or a track (a cover, a row, a name):
 * a right click opens its menu, and holding it does what Settings → Play says (in Play;
 * elsewhere a touch hold opens the menu). The click that ends a hold doesn't also open or
 * play it. With click and hold swapped, a click on what plays does the hold's action and a
 * hold plays it. Spread them on the element (they don't touch its own click). `menuOnly`:
 * a hold opens the menu whatever's chosen (the … button).
 */
export function menuProps(of: MenuTarget | (() => MenuTarget), menuOnly = false) {
  // (A function when making it costs something: made only when it opens.)
  const target = () => (typeof of === 'function' ? of() : of)
  const action = (at: { x: number; y: number }) => {
    const t = target()
    const h = holding
    return (h && !menuOnly && holdAction(t, h.action, h.go, at)) || (() => openQuickMenu(t, at))
  }
  return {
    onContextMenu: (e: ReactMouseEvent) => {
      e.preventDefault()
      e.stopPropagation()
      letGo()
      openQuickMenu(target(), { x: e.clientX, y: e.clientY })
    },
    onPointerDown: (e: ReactPointerEvent) => {
      const touch = e.pointerType === 'touch'
      // (The innermost one takes it: an artist's name in a row.)
      const marked = e.nativeEvent as Marked
      if (marked.holdTaken || (!touch && (!holding || e.button !== 0))) return
      marked.holdTaken = true
      if (touch) e.stopPropagation()
      letGo()
      held = false
      const { clientX: x, clientY: y } = e
      const el = e.currentTarget
      const player = holding?.swap && !menuOnly ? playerIn(el, e.target) : null
      ringAt(x, y, touch)
      hold = {
        x,
        y,
        timer: window.setTimeout(() => {
          letGo()
          held = true
          if (player) {
            passing = true
            player.click()
            passing = false
          } else void action({ x, y })()
        }, holdMs()),
      }
    },
    // (A scroll or a drag isn't a hold.)
    onPointerMove: (e: ReactPointerEvent) => {
      if (hold && Math.hypot(e.clientX - hold.x, e.clientY - hold.y) > 10) letGo()
    },
    onPointerUp: letGo,
    onPointerCancel: letGo,
    onPointerLeave: letGo,
    onClickCapture: (e: ReactMouseEvent) => {
      if (passing) return
      if (held) {
        held = false
        e.preventDefault()
        e.stopPropagation()
        return
      }
      // Swapped: a click on what plays does the hold's action (but plays when nothing is
      // playing yet, and when the action isn't one for it).
      const h = holding
      if (!h?.swap || menuOnly || !playerIn(e.currentTarget, e.target)) return
      const t = target()
      if ((h.action === 'next' || h.action === 'queue') && !playingOn(t.libraryId)) return
      const run = holdAction(t, h.action, h.go, { x: e.clientX, y: e.clientY })
      if (!run) return
      e.preventDefault()
      e.stopPropagation()
      void run()
    },
    // (No callout or text selection on a long press, in Safari.)
    style: { WebkitTouchCallout: 'none' } as const,
  }
}

/** Props for a cover or a row: a right click (or a hold) opens the menu; in 2-tap mode a
 * click does too. */
export function useMenuOpeners(target: MenuTarget) {
  const { tap } = usePlayerSettings()
  return {
    twoTap: tap === 'two',
    /** For the element: the right click and the hold. */
    props: menuProps(target),
    /** For the click on a cover in 2-tap mode (call it from onClick; it says if it opened). */
    tapped: (e: ReactMouseEvent): boolean => {
      if (tap !== 'two') return false
      e.preventDefault()
      e.stopPropagation()
      openQuickMenu(target, { x: e.clientX, y: e.clientY })
      return true
    },
  }
}

// --- what's in it -----------------------------------------------------------------------------

/** `more`: it opens a page of the menu (it stays open) rather than doing something. */
/** `out`: it opens another site (an icon at the row's end says so). */
export type MenuItem = { id: string; label: string; icon: string; action: () => void | Promise<void>; more?: boolean; out?: boolean }

export async function albumSongs(libraryId: number, key: number): Promise<number[]> {
  const album = await unwrap(
    api.GET('/api/libraries/{library_id}/library/albums/{item_key}', { params: { path: { library_id: libraryId, item_key: key } } }),
  )
  return album.tracks.map((t) => t.item_key)
}

/** Only what applies: play next and add to the queue when something's playing; going to the
 * album or artist when you're not on its page; versions when there are some. */
export function menuItems(
  t: MenuTarget,
  ctx: {
    playing: boolean
    path: string
    versions: boolean
    go: (to: string) => void
    showVersions: () => void
    /** Admins: mark a track as a cover (or not one), for everyone. */
    cover?: () => void
    /** Dev mode (see private/dev-mode.md): a track's loudness as measured. */
    loudness?: () => void
    /** Admins, outside Play, in a library of Humpback's own: say an artist or an album is
     * the same as another. */
    merge?: () => void
    /** An album's, a track's or an artist's info panel: about it, and its tags. */
    info?: () => void
    /** Pinned to Play's sidebar (when there is one): the item to pin or unpin it. */
    pinned?: boolean
    togglePin?: () => void
    /** Public links are on: the item to share an album or a song. */
    share?: () => void
    /** Public links are on: a playlist's items to make a mix tape or burn a CD of it. */
    mix?: (kind: 'tape' | 'cd') => void
    /** A song's 40-second preview (Play has no preview button on its rows), and whether it's
     * playing now (the item stops it). */
    preview?: () => void
    previewing?: boolean
    /** Songs and albums: the page of your playlists to add it to. */
    addTo?: () => void
    /** Songs, albums and artists, outside Play: the page of collections to add it to. */
    collect?: () => void
    /** An artist of this server's own: takes them out of My library or, for one who isn't in
     * it (known while it's what's shown), adds them. */
    exclude?: () => void
    include?: () => void
    /** An artist in My library, while it's what's shown: the page of both ways to leave them out. */
    mine?: () => void
    /** Another of your players is open: the page of players to play it on. */
    playOn?: () => void
    /** What's ahead in the queue can be changed (a song in it: moved up, or taken out), and
     * the item playing. */
    queue?: { playingItem: number } | null
    /** An artist not in the library: Lidarr's on (the item opens its dialog), or else you
     * can ask for music (the item goes to Requests). */
    lidarr?: () => void
    request?: boolean
  },
): MenuItem[] {
  const items: MenuItem[] = []
  const add = (id: string, label: string, icon: string, action: () => void | Promise<void>, more = false) =>
    items.push({ id, label, icon, action, more })
  const addTo = () => {
    if (ctx.addTo) add('addto', 'Add to a playlist', ICONS.listAdd, ctx.addTo, true)
    if (ctx.collect) add('collect', 'Add to a collection', ICONS.collection, ctx.collect, true)
  }
  const playOn = () => {
    if (ctx.playOn) add('playon', 'Play on…', ICONS.speaker, ctx.playOn, true)
  }
  const pin = () => {
    if (ctx.togglePin)
      add('pin', ctx.pinned ? 'Unpin from the sidebar' : 'Pin to the sidebar', ctx.pinned ? ICONS.unpin : ICONS.pin, ctx.togglePin)
    return items
  }
  if (t.kind === 'outside') {
    const name = encodeURIComponent(t.title)
    if (ctx.lidarr) add('lidarr', 'Add to Lidarr…', ICONS.download, ctx.lidarr)
    else if (ctx.request) add('request', 'Request them', ICONS.request, () => ctx.go(`/library/requests?q=${name}`))
    const outside = (id: string, label: string, icon: string, url: string) =>
      items.push({ id, label, icon, action: () => void window.open(url, '_blank', 'noopener'), out: true })
    outside('lastfm', 'Open on Last.fm', ICONS.web, `https://www.last.fm/music/${name.replace(/%20/g, '+')}`)
    outside('gigs', 'Find gigs on Songkick', ICONS.ticket, `https://www.songkick.com/search?type=artists&query=${name}`)
    return items
  }
  if (t.kind === 'radio') {
    const st = t.station
    add('play', `Play ${t.title}`, ICONS.play, () => startStation(t.libraryId, { id: st.id, name: st.name, spec: st, rules: st.rules }))
    playOn()
    if (ctx.path !== `/play/radios/${st.id}`) add('edit', 'Edit the radio', ICONS.edit, () => ctx.go(`/play/radios/${st.id}`))
    return pin()
  }
  if (t.kind === 'playlist') {
    const key = t.builtKey
    if (key !== null) {
      add('play', 'Play', ICONS.play, () => start(t.libraryId, { kind: 'playlist', key }, t.title))
      add('shuffle', 'Shuffle', ICONS.shuffle, () => start(t.libraryId, { kind: 'playlist', key, shuffle: true }, t.title))
      playOn()
    }
    if (t.id !== null && ctx.path !== `/library/playlists/${t.id}/songs`)
      add('playlist', 'Go to the playlist', ICONS.queue, () => ctx.go(`/library/playlists/${t.id}/songs`))
    if (ctx.mix) {
      const mix = ctx.mix
      add('tape', 'Create a mix tape', ICONS.tape, () => mix('tape'))
      add('cd', 'Burn a CD', ICONS.cd, () => mix('cd'))
    }
    return pin()
  }
  if (t.kind === 'collection') {
    add('play', 'Play', ICONS.play, () => start(t.libraryId, { kind: 'collection', key: t.key }, t.title))
    add('shuffle', 'Shuffle', ICONS.shuffle, () => start(t.libraryId, { kind: 'collection', key: t.key, shuffle: true }, t.title))
    playOn()
    if (ctx.path !== `/library/collections/${t.key}`)
      add('collection', 'Go to the collection', ICONS.collection, () => ctx.go(`/library/collections/${t.key}`))
    return items
  }
  if (t.kind === 'album') {
    add('play', 'Play', ICONS.play, () => start(t.libraryId, { kind: 'album', key: t.key }, t.title))
    add('shuffle', 'Shuffle', ICONS.shuffle, () => start(t.libraryId, { kind: 'album', key: t.key, shuffle: true }, t.title))
    playOn()
    if (ctx.playing) {
      add('next', 'Play next', ICONS.next, async () => queueSongs(t.libraryId, await albumSongs(t.libraryId, t.key), 'next', t.title))
      add('queue', 'Add to the queue', ICONS.queue, async () =>
        queueSongs(t.libraryId, await albumSongs(t.libraryId, t.key), 'end', t.title),
      )
    }
    add('radio', 'Album radio', ICONS.radio, () => startItemRadio(t.libraryId, 'album', t.key, t.title))
    if (ctx.info) add('info', 'Info…', ICONS.info, ctx.info)
    addTo()
    if (t.artistKey && ctx.path !== `/library/artists/${t.artistKey}`)
      add('artist', 'Go to the artist', ICONS.artist, () => ctx.go(`/library/artists/${t.artistKey}`))
    if (ctx.path !== `/library/albums/${t.key}`) add('album', 'Go to the album', ICONS.album, () => ctx.go(`/library/albums/${t.key}`))
    if (ctx.share) add('share', 'Share a link', ICONS.share, ctx.share)
    if (ctx.merge) add('merge', 'Merge with…', ICONS.merge, ctx.merge)
    return pin()
  }
  if (t.kind === 'artist') {
    add('play', 'Play', ICONS.play, () => start(t.libraryId, { kind: 'artist', key: t.key }, t.title))
    add('shuffle', 'Shuffle', ICONS.shuffle, () => start(t.libraryId, { kind: 'artist', key: t.key, shuffle: true }, t.title))
    playOn()
    add('radio', 'Artist radio', ICONS.radio, () => startItemRadio(t.libraryId, 'artist', t.key, t.title))
    if (ctx.collect) add('collect', 'Add to a collection', ICONS.collection, ctx.collect, true)
    if (ctx.exclude) add('exclude', 'Exclude from my library', ICONS.exclude, ctx.exclude)
    if (ctx.include) add('include', 'Add to my library', ICONS.include, ctx.include)
    if (ctx.mine) add('mine', 'My library', ICONS.artist, ctx.mine, true)
    if (ctx.info) add('info', 'Info…', ICONS.info, ctx.info)
    if (ctx.path !== `/library/artists/${t.key}`) add('artist', 'Go to the artist', ICONS.artist, () => ctx.go(`/library/artists/${t.key}`))
    if (ctx.merge) add('merge', 'Merge with…', ICONS.merge, ctx.merge)
    return pin()
  }
  // A song.
  const songs = t.songs?.length ? t.songs : [t.key]
  add(
    'play',
    'Play',
    ICONS.play,
    t.play ?? (() => start(t.libraryId, { kind: 'songs', item_keys: songs, start_item_key: t.key }, t.album ?? t.title)),
  )
  playOn()
  if (t.queueItem !== undefined) {
    // (In the queue already: moved up, or taken out.)
    if (ctx.queue) {
      const { playingItem } = ctx.queue
      if (t.queueItem !== playingItem) {
        add('next', 'Play next', ICONS.next, () =>
          moveQueueItem(t.queueItem!, playingItem).catch((error) => showError(errorMessage(error))),
        )
        add('remove', 'Remove from the queue', ICONS.remove, () => removeWithUndo(t.queueItem!))
      }
    }
  } else if (ctx.playing) {
    add('next', 'Play next', ICONS.next, () => queueSongs(t.libraryId, [t.key], 'next'))
    add('queue', 'Add to the queue', ICONS.queue, () => queueSongs(t.libraryId, [t.key], 'end'))
  }
  add('radio', 'Track radio', ICONS.radio, () => startItemRadio(t.libraryId, 'song', t.key, t.title))
  if (ctx.preview)
    add('preview', ctx.previewing ? 'Stop the preview' : 'Play a preview', ctx.previewing ? ICONS.stop : ICONS.note, ctx.preview)
  if (ctx.info) add('info', 'Info…', ICONS.info, ctx.info)
  if (ctx.versions) add('versions', 'Show versions', ICONS.versions, ctx.showVersions)
  if (ctx.cover) add('cover', 'Mark as a cover…', ICONS.cover, ctx.cover)
  if (ctx.loudness) add('loudness', 'Loudness…', ICONS.loudness, ctx.loudness)
  addTo()
  if (t.albumKey && ctx.path !== `/library/albums/${t.albumKey}`)
    add('album', 'Go to the album', ICONS.album, () => ctx.go(`/library/albums/${t.albumKey}`))
  if (t.artistKey && ctx.path !== `/library/artists/${t.artistKey}`)
    add('artist', 'Go to the artist', ICONS.artist, () => ctx.go(`/library/artists/${t.artistKey}`))
  if (ctx.share) add('share', 'Share a link', ICONS.share, ctx.share)
  return items
}

/** A tag: what edits files' tags. */
export const TAG_ICON = 'M20.6 13.4l-7.2 7.2a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8zM7.5 7.5h.01'

/** Info: what opens an info panel. */
export const INFO_ICON = 'M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 11v5M12 7.5v.01'

const ICONS = {
  play: 'M7 4.5v15l13-7.5z',
  // Play on another player: a speaker, as the Playing on button.
  speaker: 'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2ZM12 14m-4 0a4 4 0 1 0 8 0a4 4 0 1 0-8 0M12 6h.01',
  loudness: 'M3 12h2M7 8v8M11 4v16M15 9v6M19 11v2',
  // A preview: a note (not a play icon: the song's own play button is beside it).
  note: 'M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z',
  stop: 'M6 6h12v12H6z',
  listAdd: 'M3 6h12M3 12h12M3 18h6M17 14v6M14 17h6',
  collection: 'M4 7h16M6 4h12M3 10h18v10H3z',
  shuffle: 'M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5',
  next: 'M3 6h12M3 12h12M3 18h7M17 13l4 3-4 3z',
  queue: 'M3 6h13M3 12h13M3 18h9M19 14v7M16 18l3 3 3-3',
  radio:
    'M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4M19 5a10 10 0 0 1 0 14M5 19A10 10 0 0 1 5 5',
  versions: 'M8 3h11a2 2 0 0 1 2 2v11M4 7h11a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V7z',
  cover: 'M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3',
  album: 'M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0',
  artist: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  // A person, with a minus or a plus.
  exclude: 'M10 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21a8 8 0 0 1 13-6.2M16 19h6',
  include: 'M10 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21a8 8 0 0 1 13-6.2M16 19h6M19 16v6',
  share: 'M12 3v12M7 8l5-5 5 5M5 14v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5',
  tape: 'M4.5 5h15a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM8 11m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M16 11m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M6.5 19l1.5-3.5h8l1.5 3.5',
  cd: 'M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M12 12m-2.5 0a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0-5 0M12 6a6 6 0 0 0-6 6',
  merge: 'M6 3v6a6 6 0 0 0 6 6h0a6 6 0 0 0 6-6V3M12 15v6M9 18l3 3 3-3',
  edit: 'M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4zM13.5 6.5l4 4',
  tag: TAG_ICON,
  info: INFO_ICON,
  pin: 'M12 17v5M8 3h8l-1 6 3 3v2H6v-2l3-3z',
  unpin: 'M12 17v5M8 3h8l-1 6 3 3v2H6v-2l3-3zM3 3l18 18',
  download: 'M12 3v12M7 10l5 5 5-5M5 21h14',
  request: 'M4 5h16v11H8l-4 4zM12 8v5M9.5 10.5h5',
  web: 'M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0-18 0M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18',
  ticket: 'M3 8a2 2 0 0 0 0 4v4h18v-4a2 2 0 0 1 0-4V4H3zM14 4v16',
  remove: 'M4 7h16M10 11v6M14 11v6M5 7l1 13a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1l1-13M9 7V4h6v3',
}

/** The menu that's open (for the one QuickMenu in the layout). */
export function useOpenMenu(): Open | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => open,
    () => open,
  )
}
