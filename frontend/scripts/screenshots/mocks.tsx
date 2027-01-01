/**
 * The app with its API mocked, for screenshots (the website's and the README's): made-up
 * artists, albums and tracks with cartoon covers (music.ts), so no one's real library or
 * artwork is shown.
 * Loaded by index.html; shoot.mjs drives it. Nothing here is part of the app. The demo
 * (demo/, demo.plekstender.com) runs on it too (`HUMPBACK_DEMO`): there, tracks really play (a
 * silent file of each one's length, so time moves on), what's changed is kept for the visit,
 * and the address opened is the page shown.
 */
import { exploreRoutes, liveSettings, moved, overviewTotals } from './explore'
import { ALBUMS as MUSIC, ARTISTS, LYRICS, drawnCover } from './music'
import { inMyLibrary, myLibraryRoutes, myLibrarySeen } from './myLibrary'

const DEMO = Boolean((globalThis as { HUMPBACK_DEMO?: boolean }).HUMPBACK_DEMO)

const PAL = [
  ['#e8794a', '#5b1d3c'],
  ['#3d7fd6', '#141c3a'],
  ['#2e9e7b', '#0f2a26'],
  ['#d9a441', '#3b2208'],
  ['#a35bd6', '#24113a'],
  ['#d6455b', '#2a0d16'],
  ['#5bc0d6', '#0d2a33'],
  ['#c2c25b', '#2a2a0d'],
]
const hash = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7)
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;')
const stationCover = (name: string, colours?: string[]) => {
  const [a, b] = colours ? [colours[0], colours[2] ?? colours[1]] : PAL[hash(name) % PAL.length]
  return (
    'data:image/svg+xml,' +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="600" height="600" fill="url(#g)"/><text x="44" y="150" font-family="Impact, Haettenschweiler, sans-serif" font-size="84" fill="white">${esc(name.toUpperCase().split(', ')[0])}</text>${name.includes(', ') ? `<text x="44" y="245" font-family="Impact, sans-serif" font-size="84" fill="white">${esc(name.toUpperCase().split(', ')[1])}</text>` : ''}</svg>`,
    )
  )
}
// Plex's mixes, each with the bands it draws on (by their place in MUSIC): its cover is a
// mosaic of four of their albums, as Plex draws a mix's.
const MIXES: [string, number[]][] = [
  ['Satin Tube Mix', [0, 15, 22, 25]],
  ['Classic Rock Mix', [2, 5, 11, 17]],
  ['Late Night Mix', [9, 13, 6, 7]],
  ['Britpop Mix', [19, 20, 12, 14]],
  ['Discovery Mix', [1, 8, 23, 24]],
]
const mosaic = (name: string, albums: number[]) =>
  'data:image/svg+xml,' +
  encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><defs><linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset=".45" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".9"/></linearGradient></defs>${albums.map((a, k) => `<image href="${MUSIC[a].art}" x="${(k % 2) * 300}" y="${Math.floor(k / 2) * 300}" width="300" height="300"/>`).join('')}<rect width="600" height="600" fill="url(#shade)"/><text x="40" y="548" font-family="'Avenir Next', Futura, 'Helvetica Neue', sans-serif" font-size="50" font-weight="700" letter-spacing="-1" fill="white">${esc(name)}</text></svg>`,
  )
const cover = (name: string, round = false) => {
  const drawn = drawnCover(name)
  if (drawn) return drawn
  const mix = MIXES.find(([title]) => title === name)
  if (mix) return mosaic(...mix)
  const [a, b] = PAL[hash(name) % PAL.length]
  const k = hash(name + 'x')
  const shape =
    k % 3 === 0
      ? `<circle cx="300" cy="260" r="${120 + (k % 60)}" fill="none" stroke="white" stroke-opacity=".55" stroke-width="10"/>`
      : k % 3 === 1
        ? `<rect x="150" y="120" width="300" height="300" transform="rotate(${k % 40} 300 270)" fill="white" fill-opacity=".14"/>`
        : `<path d="M0 ${380 + (k % 80)} Q 300 ${200 + (k % 100)} 600 ${360 + (k % 60)} L600 600 L0 600Z" fill="white" fill-opacity=".16"/>`
  const text = round
    ? ''
    : `<text x="40" y="548" font-family="'Avenir Next', Futura, 'Helvetica Neue', sans-serif" font-size="50" font-weight="700" letter-spacing="-1" fill="white">${esc(name.slice(0, 22))}</text>`
  return (
    'data:image/svg+xml,' +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="600" height="600" fill="url(#g)"/>${shape}${text}</svg>`,
    )
  )
}
const N = MUSIC.length
/** The album or artist an address is about (by its key: albums from 200, artists from 100). */
const which = (url: URL, from: number) => Math.min(N - 1, Math.max(0, Number(/(\d+)$/.exec(url.pathname)?.[1] ?? from) - from))
const artItem = (i: number) => ({ item_key: 100 + i, title: ARTISTS[i], thumb: `/cover/${ARTISTS[i]}?round` })
const albumItem = (i: number) => ({
  item_key: 200 + i,
  title: MUSIC[i].title,
  year: MUSIC[i].year,
  thumb: `/cover/${MUSIC[i].title}`,
  popularity: null,
  critic_rating: null,
  track_count: 10,
  user_rating: i % 3 ? null : 8,
  plays: 12 - (i % 9),
  play_rank: 0.5,
  release_type: 'Album',
  video: null,
  lyrics: null,
  artist_item_key: 100 + i,
  artist_title: ARTISTS[i],
  added_at: '2026-01-01T00:00:00Z',
})
// Track k of album a is row a + k·N (so the rows go round the albums, one track of each at a time).
const row = (i: number) => {
  const al = i % N
  const { title: album, year, tracks, genre } = MUSIC[al]
  const ar = al
  return {
    item_key: 5000 + i,
    title: tracks[Math.floor(i / N) % tracks.length],
    artist: ARTISTS[ar],
    artist_item_key: 100 + ar,
    album_title: album,
    album_item_key: 200 + al,
    album_thumb: `/cover/${album}`,
    year,
    disc: 1,
    number: (i % 10) + 1,
    duration_ms: 180000 + ((i * 7919) % 160000),
    plays: (i * 31) % 17,
    last_played: i % 3 ? new Date(Date.now() - i * 3600e3).toISOString() : null,
    user_rating: i % 4 === 0 ? 8 : i % 7 === 0 ? 10 : null,
    added_at: new Date(Date.now() - i * 86400e3).toISOString(),
    popularity: (i * 7717) % 900000,
    genres: [genre],
    format: i % 5 ? 'flac' : 'mp3',
    size: 20e6 + ((i * 1234567) % 30e6),
    lyrics: ['synced', 'plain', 'none', 'word', null][i % 5],
    country: ['NO', 'GB', 'US', 'SE', 'IE', 'AU'][ar % 6],
  }
}
/** An album's tracks, as its page lists them (track k of album a is row a + k·N). */
const tracksOf = (a: number) =>
  MUSIC[a].tracks.map((title, k) => {
    const r = row(a + k * N)
    return {
      item_key: r.item_key,
      title,
      original_title: null,
      disc: 1,
      number: k + 1,
      duration_ms: r.duration_ms,
      popularity: 1000 - k * 90,
      user_rating: k === 0 ? 8 : null,
      plays: 3 + ((a + k) % 5),
      album_item_key: 200 + a,
      album_title: MUSIC[a].title,
      album_thumb: `/cover/${MUSIC[a].title}`,
      artist_item_key: 100 + a,
      listens: 3,
      seen_live: 0,
      cover_of: null,
      lyrics: null,
    }
  })
const listensOf = (n: number) => ({
  listens: n,
  first_at: '2021-03-02T20:00:00Z',
  last_at: '2026-11-30T21:00:00Z',
  years: [
    { year: 2024, listens: Math.round(n * 0.3) },
    { year: 2025, listens: Math.round(n * 0.45) },
    { year: 2026, listens: Math.round(n * 0.25) },
  ],
  songs: [],
  artist_keys: [],
  album_key: null,
})
const item = (i: number) => {
  const r = row(i)
  return {
    item_id: 1000 + i,
    item_key: r.item_key,
    title: r.title,
    artist: r.artist,
    album: r.album_title,
    year: r.year,
    album_item_key: r.album_item_key,
    artist_item_key: r.artist_item_key,
    duration_ms: r.duration_ms,
    thumb: r.album_thumb,
    codec: 'flac',
    container: 'flac',
    bitrate: 1411,
    sampling_rate: 44100,
    bit_depth: 16,
    loudness: -9,
    gain: -9,
    peak: 1,
    start_ramp: [],
    end_ramp: [],
  }
}
// What plays: the first album, in order (until something else is played).
const queue = {
  queue_id: 55,
  version: 1,
  selected_item_id: 1000,
  total: MUSIC[0].tracks.length,
  shuffled: false,
  items: MUSIC[0].tracks.map((_, k) => ({ ...item(k * N), item_id: 1000 + k })),
}
type QueueAsk = {
  kind: string
  key?: number | null
  item_keys?: number[] | null
  shuffle?: boolean
  start_item_key?: number | null
  station?: { id?: number | null; name: string; spec: Record<string, unknown>; rules?: unknown } | null
}
type Playing = typeof queue & {
  station?: { id: number | null; name: string; spec: Record<string, unknown>; rules: unknown; started_at: string } | null
  dj?: string | null
}
let playing: Playing = queue
let nextItem = 2000
const itemOf = (key: number) => ({ ...item(key - 5000), item_id: nextItem++ })
const shuffled = <T,>(xs: T[]) =>
  xs
    .map((x) => [Math.random(), x] as const)
    .sort((a, b) => a[0] - b[0])
    .map(([, x]) => x)
const albumKeys = (a: number) => MUSIC[a].tracks.map((_, k) => 5000 + a + k * N)
/** A dozen tracks from anywhere, none of those given. */
const anyDozen = (not: number[] = []) =>
  shuffled(Array.from({ length: N * 5 }, (_, i) => 5000 + i).filter((k) => !not.includes(k))).slice(0, 12)
/** A queue as asked for: an album's or an artist's tracks, the tracks given, or (a radio, a
 * station, a mix…) a dozen from anywhere. */
function newQueue(ask: QueueAsk) {
  const keys =
    ask.kind === 'album' || ask.kind === 'artist'
      ? albumKeys(Math.min(N - 1, Math.max(0, (ask.key ?? 0) - (ask.kind === 'album' ? 200 : 100))))
      : ask.item_keys?.length
        ? ask.item_keys
        : anyDozen()
  const items = (ask.shuffle ? shuffled(keys) : keys).map(itemOf)
  const first = items.find((x) => x.item_key === ask.start_item_key) ?? items[0]
  // (A station's queue says so, as the server's does; anything else has the person's DJ on it.)
  const st = ask.kind === 'station' && ask.station ? ask.station : null
  playing = {
    queue_id: 55,
    version: 1,
    selected_item_id: first.item_id,
    total: items.length,
    shuffled: Boolean(ask.shuffle),
    items,
    station: st
      ? {
          id: st.id ?? null,
          name: st.name,
          spec: st.spec,
          rules: st.rules ?? { queue: 'shown', skip: true, back: true },
          started_at: new Date().toISOString(),
        }
      : null,
    dj: st ? null : (((prefs.player as Record<string, unknown> | undefined)?.guest_dj as string | undefined) ?? null),
  }
  return playing
}
/** The queue changed (in place), one version on. */
function changed(change: (items: Playing['items']) => void, shuffle = playing.shuffled) {
  const items = [...playing.items]
  change(items)
  playing = { ...playing, version: playing.version + 1, items, total: items.length, shuffled: shuffle }
  return playing
}
let prefs: Record<string, unknown> = {
  play_home: ['played', 'mixes', 'radios', 'repeat', 'rediscover', 'artists'],
  play_pins: [
    { kind: 'album', key: '200', title: MUSIC[0].title, subtitle: ARTISTS[0], thumb: `/cover/${MUSIC[0].title}` },
    { kind: 'artist', key: '101', title: ARTISTS[1], thumb: `/cover/${ARTISTS[1]}?round` },
  ],
  player: { tap: 'one', mini_size: 'm', cover_side: 'left', track_list: 'flip', sidebar: true },
  background: { mode: 'off', family: 'blue', speed: 'normal', blur: 0 },
}
const me = () => ({ id: 1, username: 'alex', email: null, thumb_url: null, is_admin: true, preferences: prefs })
const stationsMine = [
  {
    id: 1,
    name: 'Your library, tuned',
    picture: 3,
    picture_preset: null,
    picture_colours: null,
    source: { kind: 'library' },
    dj: 'bridge',
    left_out: [],
    dials: { energy: 0, popularity: 0, rating: 0 },
    rules: { queue: 'shown', skip: true, back: true },
    ready_made: 'library',
  },
  {
    id: 2,
    name: 'Real radio',
    picture: 5,
    picture_preset: null,
    picture_colours: null,
    source: { kind: 'library' },
    dj: 'bridge',
    left_out: [],
    dials: { energy: 0, popularity: 1, rating: 0 },
    rules: { queue: 'next', skip: false, back: false },
    ready_made: 'real',
  },
]
const preset = (id: number, name: string, style: Record<string, unknown>, def = false) => ({
  id,
  name,
  is_default: def,
  for_gigs: false,
  style: {
    background: 'gradient',
    pattern: 'stripes',
    colors: ['#f2ad45', '#d95926', '#3a1c4a'],
    font: 'Anton',
    text_color: '#ffffff',
    text_size: 'normal',
    text_case: 'upper',
    position: 'bottomleft',
    shadow: true,
    panel: false,
    tag: '',
    ...style,
  },
})
const routes: [RegExp, string, (body: unknown, url: URL) => unknown][] = [
  [/^\/api\/auth\/me$/, 'GET', () => me()],
  [/^\/api\/auth\/me\/preferences$/, 'PUT', (b) => ((prefs = { ...prefs, ...(b as object) }), me())],
  [
    /^\/api\/libraries$/,
    'GET',
    () => [
      {
        id: 1,
        machine_identifier: 'x',
        name: 'Home',
        kind: 'own',
        shared: 'none',
        ...myLibrarySeen(),
        is_owner: true,
        approved: true,
        connection_kind: 'local',
        music_section_keys: ['3'],
        last_connected_at: null,
      },
    ],
  ],
  [/^\/api\/libraries\/1\/sync$/, 'GET', () => ({ active: null, last: { status: 'succeeded' }, counts: {} })],
  [
    /^\/api\/libraries\/1\/player\/recent$/,
    'GET',
    () => MUSIC.map((a, i) => ({ kind: 'album', item_key: 200 + i, title: a.title, subtitle: a.artist, thumb: `/cover/${a.title}` })),
  ],
  [
    /^\/api\/libraries\/1\/player\/hubs$/,
    'GET',
    () => [
      {
        id: 'music.recent.played',
        title: 'Recently played',
        items: MUSIC.map((a, i) => ({
          kind: 'album',
          item_key: 200 + i,
          title: a.title,
          subtitle: a.artist,
          thumb: `/cover/${a.title}`,
        })),
      },
    ],
  ],
  [
    /^\/api\/libraries\/1\/player\/mixes$/,
    'GET',
    () =>
      MIXES.map(([t, bands], i) => ({
        title: t,
        key: `/library/metadata/${300 + i}`,
        subtitle: `${ARTISTS[bands[0]]}, ${ARTISTS[bands[1]]} and more`,
        thumb: `/cover/${t}`,
      })),
  ],
  [
    /^\/api\/stats\/overview$/,
    'GET',
    (_, url) => ({
      ...overviewTotals(url),
      top_albums: MUSIC.map((a, i) => ({
        item_key: 200 + i,
        name: a.title,
        artist: a.artist,
        thumb: `/cover/${a.title}`,
        listens: 30 - i,
        ...moved(i, 30 - i),
      })),
      top_artists: ARTISTS.map((n, i) => ({
        item_key: 100 + i,
        name: n,
        artist: null,
        thumb: `/cover/${n}?round`,
        listens: 80 - i * 5,
        ...moved(i, 80 - i * 5),
      })),
      top_tracks: Array.from({ length: 12 }, (_, i) => ({
        item_key: 200 + (i % N),
        track_item_key: 5000 + i,
        name: row(i).title,
        artist: row(i).artist,
        artist_item_key: row(i).artist_item_key,
        thumb: row(i).album_thumb,
        listens: 24 - i,
        ...moved(i, 24 - i),
      })),
    }),
  ],
  [
    /^\/api\/stats\/rediscover$/,
    'GET',
    () => ({
      forgotten: {
        items: Array.from({ length: 12 }, (_, i) => {
          const r = row(i + 20)
          return {
            item_key: r.item_key,
            title: r.title,
            artist: r.artist,
            album: r.album_title,
            album_item_key: r.album_item_key,
            artist_item_key: r.artist_item_key,
            thumb: r.album_thumb,
          }
        }),
      },
    }),
  ],
  [
    /^\/api\/libraries\/1\/library\/recent$/,
    'GET',
    () => MUSIC.map((a, i) => ({ item_key: 200 + i, title: a.title, subtitle: a.artist, thumb: `/cover/${a.title}` })).reverse(),
  ],
  [/^\/api\/libraries\/1\/radio\/stations$/, 'GET', () => stationsMine],
  // (Dragged into another order: kept, until a reload.)
  [
    /^\/api\/libraries\/1\/radio\/stations\/order$/,
    'PUT',
    (b) => {
      const ids = (b as { ids: number[] }).ids
      stationsMine.sort((x, y) => ids.indexOf(x.id) - ids.indexOf(y.id))
      return null
    },
  ],
  [
    /^\/api\/libraries\/1\/player\/stations$/,
    'GET',
    () =>
      ['Library Radio', 'Deep Cuts Radio', 'Time Travel Radio'].map((title, i) => ({
        title,
        station: `/library/sections/3/stations/${i + 1}`,
        thumb: null,
      })),
  ],
  [/^\/api\/libraries\/1\/player\/sessions$/, 'GET', () => []],
  [/^\/api\/libraries\/1\/playlists$/, 'GET', () => []],
  [
    /^\/api\/libraries\/1\/ratings\/(\d+)$/,
    'GET',
    (_b, u) => ({ item_key: Number(u.pathname.split('/').pop()), item_type: 'album', user_rating: 7 }),
  ],
  [/^\/api\/libraries\/1\/player\/queues$/, 'POST', (b) => newQueue(b as QueueAsk)],
  [/^\/api\/libraries\/1\/player\/queues\/\d+$/, 'GET', () => playing],
  [
    /^\/api\/libraries\/1\/player\/queues\/\d+\/items$/,
    'POST',
    (b) =>
      changed((items) => {
        const ask = b as { item_keys: number[]; after_item_id?: number | null }
        const at = ask.after_item_id == null ? items.length : items.findIndex((x) => x.item_id === ask.after_item_id) + 1
        items.splice(at, 0, ...ask.item_keys.map(itemOf))
      }),
  ],
  [
    /^\/api\/libraries\/1\/player\/queues\/\d+\/items\/\d+\/move$/,
    'POST',
    (b, url) =>
      changed((items) => {
        const id = Number(/items\/(\d+)/.exec(url.pathname)![1])
        const [moved] = items.splice(
          items.findIndex((x) => x.item_id === id),
          1,
        )
        const after = (b as { after_item_id?: number | null }).after_item_id
        items.splice(after == null ? 0 : items.findIndex((x) => x.item_id === after) + 1, 0, moved)
      }),
  ],
  [
    /^\/api\/libraries\/1\/player\/queues\/\d+\/shuffle$/,
    'POST',
    (b) =>
      changed(
        (items) => {
          if ((b as { shuffle: boolean }).shuffle) items.splice(1, items.length, ...shuffled(items.slice(1)))
        },
        Boolean((b as { shuffle: boolean }).shuffle),
      ),
  ],
  [
    /^\/api\/libraries\/1\/player\/queues\/\d+\/items\/\d+$/,
    'DELETE',
    (_, url) =>
      changed((items) => {
        const id = Number(/items\/(\d+)$/.exec(url.pathname)![1])
        items.splice(
          items.findIndex((x) => x.item_id === id),
          1,
        )
      }),
  ],
  // (What's playing, as the server keeps it: MOAR! and a station's dials go from there.)
  [
    /^\/api\/libraries\/1\/player\/timeline$/,
    'POST',
    (b) => {
      const at = (b as { item_id?: number }).item_id
      if (at !== undefined && playing.items.some((x) => x.item_id === at)) playing = { ...playing, selected_item_id: at }
      return { queue_version: playing.version }
    },
  ],
  // The DJ on what plays (kept for the person, as the server keeps it).
  [
    /^\/api\/libraries\/1\/player\/queues\/\d+\/dj$/,
    'PUT',
    (b) => {
      const dj = (b as { dj: string | null }).dj
      prefs = { ...prefs, player: { ...(prefs.player as object), guest_dj: dj } }
      playing = { ...playing, dj }
      return playing
    },
  ],
  // A station's dials turned: what it picked further ahead goes, and a dozen new come (nothing
  // turned: just more of it, at the end).
  [
    /^\/api\/libraries\/1\/player\/queues\/\d+\/station$/,
    'POST',
    (b) => {
      if (!playing.station) return null
      const turned = b as Record<string, unknown>
      const station = { ...playing.station, spec: { ...playing.station.spec, ...turned } }
      const at = playing.items.findIndex((x) => x.item_id === playing.selected_item_id)
      const kept = Object.keys(turned).length ? playing.items.slice(0, Math.max(at, 0) + 2) : playing.items
      playing = { ...playing, station, items: kept }
      return changed((items) => items.push(...anyDozen(items.map((x) => x.item_key)).map(itemOf)))
    },
  ],
  // MOAR!: one from anywhere, after the playing track and MOAR!'s before it.
  [
    /^\/api\/libraries\/1\/player\/queues\/\d+\/moar$/,
    'POST',
    () => {
      const [key] = anyDozen(playing.items.map((x) => x.item_key))
      const added = { ...itemOf(key), added_by: 'moar' }
      const queue = changed((items) => {
        let at = items.findIndex((x) => x.item_id === playing.selected_item_id) + 1
        while ((items[at] as { added_by?: string } | undefined)?.added_by === 'moar') at += 1
        items.splice(at, 0, added)
      })
      return { queue, added: { item_key: key, title: added.title, artist: added.artist } }
    },
  ],
  [
    /^\/api\/libraries\/1\/player\/tracks\/\d+\/lyrics$/,
    'GET',
    () => ({ kind: 'synced', lines: LYRICS.map((text, k) => ({ time_ms: k * 5000, text, words: [] })) }),
  ],
  [
    /^\/api\/libraries\/1\/library\/albums$/,
    'GET',
    () => ({ items: MUSIC.map((_, i) => albumItem(i)), total: N, offset: 0, types: { Album: N } }),
  ],
  [
    /^\/api\/libraries\/1\/library\/albums\/\d+$/,
    'GET',
    (_, url) => {
      const a = which(url, 200)
      return {
        ...albumItem(a),
        summary:
          a === 0
            ? 'Their debut, recorded in one afternoon in a borrowed kitchen: a droning viola, a very patient drummer, and one zucchini.'
            : `${MUSIC[a].artist}'s record from ${MUSIC[a].year}: ${MUSIC[a].tracks.length} tracks of ${MUSIC[a].genre.toLowerCase()}, made up for this demo.`,
        studio: a === 0 ? 'Greengrocer Records' : 'Imaginary Records',
        your_listens: listensOf(38 - (a % 30)),
        lyrics: null,
        colours: null,
        tracks: tracksOf(a),
        tags: [{ kind: 'genre', name: MUSIC[a].genre }],
      }
    },
  ],
  [
    /^\/api\/libraries\/1\/library\/artists\/\d+$/,
    'GET',
    (_, url) => {
      const a = which(url, 100)
      return {
        ...artItem(a),
        in_my_library: inMyLibrary(100 + a),
        album_count: 1,
        country: ['NO', 'GB', 'US', 'SE', 'IE', 'AU'][a % 6],
        country_code: ['NO', 'GB', 'US', 'SE', 'IE', 'AU'][a % 6],
        summary:
          a === 0
            ? "Satin Tube play slow, droning songs about errands, recorded in a converted greengrocer's on a quiet street."
            : `${ARTISTS[a]} play ${MUSIC[a].genre.toLowerCase()}, and only exist in this demo.`,
        tags: [{ kind: 'genre', name: MUSIC[a].genre }],
        similar: [1, 2, 3, 4].map((k) => ({ name: ARTISTS[(a + k) % N], item_key: 100 + ((a + k) % N) })),
        albums: [albumItem(a)],
        top_tracks: tracksOf(a),
        your_listens: listensOf(230 - a * 7),
        popularity: 420000 - a * 9000,
        plays: 230 - a * 7,
        user_rating: a % 3 ? null : 9,
        art: null,
        fanart: null,
      }
    },
  ],
  [/^\/api\/libraries\/1\/library\/artists\/\d+\/members$/, 'GET', () => ({ status: 'none', members: [] })],
  // An artist's picture, from their page (the owner's): the record, and pictures to choose from.
  [
    /^\/api\/libraries\/1\/artwork\/artists\/\d+$/,
    'GET',
    (_, url) => {
      const a = which(url, 100)
      return {
        ...artItem(a),
        status: 'none',
        source: null,
        applied_at: null,
        has_mbid: true,
        folder: null,
        folder_saved_at: null,
        folder_error: null,
        folder_queued: false,
        added_at: null,
      }
    },
  ],
  [
    /^\/api\/libraries\/1\/artwork\/artists\/\d+\/candidates$/,
    'GET',
    () => ({
      candidates: [0, 1, 2, 3, 4, 5].map((k) => ({
        token: `demo-${k}`,
        thumb: `/cover/${MUSIC[k].title}`,
        label: k ? null : 'Logo',
        likes: 12 - k * 2,
        width: 1000,
        height: 1000,
      })),
      note: null,
    }),
  ],
  [
    /^\/api\/libraries\/1\/library\/tags$/,
    'GET',
    () => [
      { id: 1, kind: 'genre', name: 'Art Rock', count: 4 },
      { id: 2, kind: 'genre', name: 'Britpop', count: 3 },
    ],
  ],
  [
    /^\/api\/libraries\/1\/playlist-art\/presets$/,
    'GET',
    () => [
      preset(1, 'Sunset', {}, true),
      preset(2, 'Stripes', { background: 'pattern', colors: ['#1f3a8a', '#c2410c', '#1f3a8a'], text_case: 'none', position: 'center' }),
      preset(3, 'Night', { colors: ['#1e3a5f', '#0b1426', '#5bc0d6'] }),
    ],
  ],
  [
    /^\/api\/libraries\/1\/playlist-art\/preview$/,
    'POST',
    (b) => {
      const st = b as { style: { colors: string[] }; title: string }
      return {
        image: stationCover(st.title || 'A station', st.style.colors),
        fits: true,
        shown: st.title,
        rows: 1,
        font_px: 100,
        photos: 0,
      }
    },
  ],
  [/^\/api\/libraries\/1\/mixes$/, 'GET', () => []],
  // Tracks to put on a mix: by title or band.
  [
    /^\/api\/libraries\/1\/mixes\/search$/,
    'GET',
    (_, url) => {
      const q = (url.searchParams.get('q') ?? '').toLowerCase()
      return Array.from({ length: N * 4 }, (_, i) => row(i))
        .filter((r) => `${r.title} ${r.artist}`.toLowerCase().includes(q))
        .slice(0, 20)
        .map((r) => ({ item_key: r.item_key, title: r.title, artist: r.artist, thumb: r.album_thumb, duration_ms: r.duration_ms }))
    },
  ],
  [
    /^\/api\/sharing$/,
    'GET',
    () => ({
      enabled: true,
      can_enable: true,
      addresses: [{ url: 'https://music.example.org', source: 'APP_URL', https: true }],
      address: 'https://music.example.org',
      expiry: 'never',
      bandwidth_mb: null,
      quality: 'original',
    }),
  ],
  [
    /^\/api\/health$/,
    'GET',
    () => ({
      status: 'ok',
      version: '0.2.0-demo',
      commit: 'demo',
      database: true,
      worker: { healthy: true, last_heartbeat: new Date().toISOString() },
    }),
  ],
  [/^\/api\/achievements$/, 'GET', () => ({ enabled: false, items: [] })],
  [
    /^\/api\/cast$/,
    'GET',
    () => ({
      app_id: null,
      receiver: 'google',
      own_app_id: null,
      hosted: 'https://gethumpback.app/cast/receiver.html',
      hosted_ready: true,
      receivers: [],
    }),
  ],
  [
    /^\/api\/libraries\/1\/library\/artists$/,
    'GET',
    () => ({
      items: ARTISTS.map((_, a) => ({
        ...artItem(a),
        popularity: 420000 - a * 9000,
        user_rating: a % 3 ? null : 9,
        plays: 230 - a * 7,
        album_count: 1,
      })),
      total: N,
      offset: 0,
      limit: 100,
    }),
  ],
  [/^\/api\/libraries\/1\/library\/albums\/index$/, 'GET', () => []],
  [/^\/api\/live\/artists\/1$/, 'GET', () => []],
  [/^\/api\/live\/artists\/1\/\d+\/gigs$/, 'GET', () => []],
  [/^\/api\/artwork\/fonts$/, 'GET', () => []],
  [
    /^\/api\/libraries\/1\/library\/artists\/\d+\/neighbours$/,
    'GET',
    (_, url) => {
      const a = Number(/artists\/(\d+)/.exec(url.pathname)![1]) - 100
      const at = (k: number) => ({ item_key: 100 + k, title: ARTISTS[k] })
      return { previous: a > 0 ? at(a - 1) : null, next: a < N - 1 ? at(a + 1) : null }
    },
  ],
  [/^\/api\/gigs\/artist\/1\/\d+$/, 'GET', () => []],
  [/^\/api\/libraries\/1\/library\/artists\/\d+\/appears-on$/, 'GET', () => ({ albums: [] })],
  [/^\/api\/libraries\/1\/library\/artists\/\d+\/covers$/, 'GET', () => ({ covers: [], covered: [] })],
  // Music news.
  [
    /^\/api\/news$/,
    'GET',
    (_, url) => {
      const mine = url.searchParams.get('about') === 'artists'
      const all = [
        {
          id: 1,
          title: `${ARTISTS[0]} announce a second album of errand songs, recorded in the same greengrocer’s`,
          artists: [{ item_key: 100, name: ARTISTS[0] }],
          site: 'The Guardian (Music)',
          hours: 2,
        },
        { id: 2, title: 'Vinyl outsells everything else for the fifth year running', artists: [], site: 'NME', hours: 3 },
        {
          id: 3,
          title: `${ARTISTS[2]} add a Stockholm date to their spring tour`,
          artists: [{ item_key: 102, name: ARTISTS[2] }],
          site: 'Stereogum',
          hours: 5,
        },
        { id: 4, title: 'The quiet return of the cassette single', artists: [], site: 'Pitchfork', hours: 8 },
        { id: 5, title: 'A festival line-up made entirely of kazoo orchestras', artists: [], site: 'Consequence', hours: 11 },
      ]
      const shown = all.filter((s) => !mine || s.artists.length).sort((a, b) => Number(!a.artists.length) - Number(!b.artists.length))
      return {
        enabled: true,
        stories: shown.map((s) => ({
          id: s.id,
          title: s.title,
          link: 'https://example.com',
          summary: null,
          site: s.site,
          published_at: new Date(Date.now() - s.hours * 3600_000).toISOString(),
          picture: false,
          artists: s.artists,
        })),
      }
    },
  ],
  [
    /^\/api\/news\/sources$/,
    'GET',
    () => [
      { id: 1, name: 'The Guardian (Music)', yours: false, left_out: false },
      { id: 2, name: 'NME', yours: false, left_out: false },
      { id: 3, name: 'Stereogum', yours: false, left_out: true },
      { id: 4, name: 'Pitchfork', yours: false, left_out: false },
      { id: 5, name: 'Consequence', yours: false, left_out: false },
    ],
  ],
  // Heard so far.
  [
    /^\/api\/libraries\/1\/library\/heard$/,
    'GET',
    () => ({ heard: 35912, songs: 94498, share: 38, artists_heard: 812, artists: 1367, albums_heard: 4120, albums: 7790 }),
  ],
  // Plex's collections.
  [
    /^\/api\/libraries\/1\/library\/collections$/,
    'GET',
    () => [
      { item_key: 950, title: 'Rainy Sundays', thumb: albumItem(3).thumb, kind: 'album', count: 6, summary: null },
      { item_key: 951, title: 'Road Trip Classics', thumb: albumItem(7).thumb, kind: 'album', count: 9, summary: null },
    ],
  ],
  [
    /^\/api\/libraries\/1\/library\/collections\/\d+$/,
    'GET',
    () => ({
      collection: {
        item_key: 950,
        title: 'Rainy Sundays',
        thumb: albumItem(3).thumb,
        kind: 'album',
        count: 6,
        summary: 'Albums for staying in while it pours.',
      },
      items: [3, 5, 8, 10, 12, 14].map((a) => ({
        item_key: 200 + a,
        title: albumItem(a).title,
        thumb: albumItem(a).thumb,
        subtitle: ARTISTS[a],
        artist_item_key: 100 + a,
        year: 2000 + a,
      })),
    }),
  ],
  // Islands and hubs: the artists by how many of their similar artists are in the library.
  [
    /^\/api\/libraries\/1\/library\/artist-links$/,
    'GET',
    (_, url) => {
      const hubs = url.searchParams.get('order') !== 'islands'
      return Array.from({ length: 12 }, (_, i) => {
        const a = hubs ? i : N - 1 - i
        const links = hubs ? 14 - i : Math.floor(i / 3)
        return { item_key: 100 + a, title: ARTISTS[a], thumb: artItem(a).thumb, links, plays: 200 - i * 9 }
      })
    },
  ],
  // Scrobbled, not in your library.
  [
    /^\/api\/today$/,
    'GET',
    () => ({
      day: '12-04',
      charts: ['billboard', 'uk', 'se'],
      pending: false,
      library: [
        {
          kind: 'album',
          year: 2019,
          years: 7,
          title: MUSIC[5].title,
          artist: ARTISTS[5],
          item_key: 205,
          artist_key: 105,
          thumb: `/cover/${MUSIC[5].title}`,
        },
        {
          kind: 'album',
          year: 2006,
          years: 20,
          title: MUSIC[2].title,
          artist: ARTISTS[2],
          item_key: 202,
          artist_key: 102,
          thumb: `/cover/${MUSIC[2].title}`,
        },
        { kind: 'formed', year: 1991, years: 35, title: ARTISTS[4], item_key: 104, artist_key: 104, thumb: `/cover/${ARTISTS[4]}?round` },
        { kind: 'born', year: 1972, years: 54, title: ARTISTS[1], item_key: 101, artist_key: 101, thumb: `/cover/${ARTISTS[1]}?round` },
      ],
      number_ones: [
        { kind: 'number_one', year: 2016, text: 'Paper Planes at Midnight', artist: 'The Lantern Kids', chart: 'billboard', link: null },
        { kind: 'number_one', year: 2016, text: 'Golden Hour Again', artist: 'Mira Holt', chart: 'uk', link: null },
        { kind: 'number_one', year: 2016, text: 'Snö i april', artist: 'Ellen Vik', chart: 'se', link: null },
        {
          kind: 'number_one',
          year: 2006,
          text: 'Monday Evening',
          artist: ARTISTS[0],
          chart: 'billboard',
          link: null,
          album_key: 200,
          artist_key: 100,
        },
        { kind: 'number_one', year: 2006, text: 'Rain on the Westway', artist: 'The Harbour Lights', chart: 'uk', link: null },
        { kind: 'number_one', year: 1996, text: 'Slow Motion Summer', artist: 'Jody Blue', chart: 'billboard', link: null },
      ],
      events: [
        {
          kind: 'event',
          year: 1984,
          text: 'Forty musicians gather in a London studio to record a charity single in a single day.',
          link: null,
        },
        {
          kind: 'event',
          year: 1969,
          text: 'A free festival on a farm draws half a million people over three days of rain and music.',
          link: null,
        },
      ],
      films: [
        { kind: 'film', year: 2000, text: 'Backstage Pass', link: null },
        { kind: 'film', year: 1984, text: 'Turn It Up to Eleven', link: null },
      ],
    }),
  ],
  [
    /^\/api\/stats\/missing-artists$/,
    'GET',
    () =>
      [
        'Velvet Lanterns',
        'The Marmalade Unit',
        'Copper Kettle Club',
        'Nightbus Choir',
        'Owl & Engine',
        'Paper Harbour',
        'Silent Disco Doctors',
        'Kite Season',
      ].map((name, i) => ({ name, listens: 640 - i * 71, last_listened_at: '2026-11-20T18:00:00Z' })),
  ],
  [
    /^\/api\/libraries\/1\/library\/artists\/\d+\/sounds-like$/,
    'GET',
    (_, url) => {
      const a = Number(/artists\/(\d+)/.exec(url.pathname)![1]) - 100
      return [5, 9, 13].map((k) => ({ name: ARTISTS[(a + k) % N], item_key: 100 + ((a + k) % N) }))
    },
  ],
  [/^\/api\/shares$/, 'GET', () => []],
  [/^\/api\/live\/settings$/, 'GET', liveSettings],
]
const setAttr = Element.prototype.setAttribute
const STATION_NAMES: Record<string, string> = { '1': 'Your library, tuned', '2': 'Real radio' }
const fix = (v: string) => {
  const plain = decodeURIComponent(v.replace(/\+/g, ' '))
  const st = /\/radio\/stations\/(\d+)\/picture/.exec(plain)
  if (st) return stationCover(STATION_NAMES[st[1]] ?? 'A station')
  const m = /\/cover\/([^?&"]+)(\?round)?/.exec(plain)
  return m ? cover(m[1], Boolean(m[2])) : v
}
Element.prototype.setAttribute = function (name: string, value: string) {
  if (this.tagName === 'IMG' && name === 'src') value = fix(value)
  return setAttr.call(this, name, value)
}
const desc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src')!
Object.defineProperty(HTMLImageElement.prototype, 'src', {
  get() {
    return desc.get!.call(this)
  },
  set(v: string) {
    desc.set!.call(this, fix(v))
  },
})
if (DEMO) {
  // A track's stream: silence as long as it is (8 kHz, 8-bit WAV, made here), so it plays for real.
  const silent = new Map<number, string>()
  const silence = (ms: number) => {
    const n = Math.max(1, Math.round((ms / 1000) * 8000))
    const out = new Uint8Array(44 + n)
    const v = new DataView(out.buffer)
    const text = (at: number, t: string) => [...t].forEach((c, i) => v.setUint8(at + i, c.charCodeAt(0)))
    text(0, 'RIFF')
    v.setUint32(4, 36 + n, true)
    text(8, 'WAVEfmt ')
    v.setUint32(16, 16, true)
    v.setUint16(20, 1, true)
    v.setUint16(22, 1, true)
    v.setUint32(24, 8000, true)
    v.setUint32(28, 8000, true)
    v.setUint16(32, 1, true)
    v.setUint16(34, 8, true)
    text(36, 'data')
    v.setUint32(40, n, true)
    out.fill(128, 44)
    return URL.createObjectURL(new Blob([out], { type: 'audio/wav' }))
  }
  const streamOf = (url: string) => {
    const m = /\/tracks\/(\d+)\/stream|\/api\/cast\/tv\/[^/]+\/(\d+)\.mp4/.exec(url)
    if (!m) return url
    const key = Number(m[1] ?? m[2])
    if (!silent.has(key)) silent.set(key, silence(key >= 5000 ? row(key - 5000).duration_ms : 200_000))
    return silent.get(key)!
  }
  const media = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'src')!
  Object.defineProperty(HTMLMediaElement.prototype, 'src', {
    get() {
      return media.get!.call(this)
    },
    set(v: string) {
      media.set!.call(this, streamOf(v))
    },
  })
} else {
  HTMLMediaElement.prototype.play = function () {
    this.dispatchEvent(new Event('playing'))
    return Promise.resolve()
  }
  const addL = EventTarget.prototype.addEventListener
  EventTarget.prototype.addEventListener = function (this: EventTarget, t: string, ...rest: never[]) {
    if (this instanceof HTMLMediaElement && t === 'error') return
    return (addL as (...a: unknown[]) => void).call(this, t, ...rest)
  } as typeof addL
}
// Library → Edit → Tags: the music folder as folders, and every tag of an album's files.
const editorFile = (a: number, n: number) => {
  const album = MUSIC[a]
  const name = `${String(n + 1).padStart(2, '0')} ${album.tracks[n]}.flac`
  return {
    file_id: a * 100 + n + 1,
    folder_id: 1,
    path: `${album.artist}/${album.title} (${album.year})/${name}`,
    format: 'flac',
    duration_ms: 180_000 + ((a * 37 + n * 53) % 140) * 1000,
    item_key: 1000 + a * 100 + n,
    error: null,
    read_only: false,
    family: 'vorbis',
    known: {
      title: [album.tracks[n]],
      artist: [album.artist],
      album: [album.title],
      albumartist: [album.artist],
      date: [String(album.year)],
      genre: [album.genre],
      tracknumber: [`${n + 1}/${album.tracks.length}`],
      discnumber: ['1/1'],
      label: ['Hamster Wheel Records'],
      ...(n % 3 === 0 ? { mood: ['Upbeat'] } : n % 3 === 1 ? { mood: ['Calm'] } : {}),
      musicbrainz_albumid: [`0b9a${a}1c4e-5d2f-4a7b-9c3e-${String(1000 + a).padStart(12, '0')}`],
    },
    other: {
      REPLAYGAIN_TRACK_GAIN: [`-${(5 + ((a + n) % 5) * 0.7).toFixed(2)} dB`],
      REPLAYGAIN_ALBUM_GAIN: [`-${(6 + (a % 4) * 0.5).toFixed(2)} dB`],
      ENCODER: ['FLAC 1.4.3'],
    },
    complete: true,
  }
}
routes.push(
  [
    /^\/api\/libraries\/1\/files\/summary$/,
    'GET',
    () => ({ mapped: true, tag_editing: true, files: 4812, matched: 4812, errors: 0, active: null, last: null }),
  ],
  [
    /^\/api\/libraries\/1\/files\/albums$/,
    'GET',
    () => ({
      items: MUSIC.slice(0, 12).map((a, i) => ({
        item_key: 200 + i,
        title: a.title,
        year: a.year,
        thumb: `/cover/${a.title}`,
        artist_item_key: 100 + i,
        artist_title: a.artist,
        files: a.tracks.length,
        differs: 0,
        differing_fields: [],
        no_mbid: i % 3 ? 0 : a.tracks.length,
        missing: i % 4 ? 0 : 1,
        errors: 0,
        skipped_at: null,
      })),
      total: 12,
      offset: 0,
      limit: 50,
      albums: N,
      counts: { any: 12, differs: 0, no_mbid: 4, missing: 3, errors: 0 },
      not_in_plex: 0,
      skipped_hidden: 0,
    }),
  ],
  [
    /^\/api\/libraries\/1\/files\/editor\/folders$/,
    'GET',
    (_b, u) => {
      const path = u.searchParams.get('path') ?? ''
      if (!u.searchParams.get('folder_id'))
        return { folders: [{ folder_id: 1, path: '', name: '/music', files: 4812, read_only: false }], files: 0 }
      if (!path) {
        const artists = [...new Set(MUSIC.map((m) => m.artist))].sort()
        return {
          folders: artists.map((artist) => ({
            folder_id: 1,
            path: artist,
            name: artist,
            files: MUSIC.filter((m) => m.artist === artist).reduce((t, m) => t + m.tracks.length, 0),
            read_only: false,
          })),
          files: 0,
        }
      }
      const albums = MUSIC.filter((m) => m.artist === path)
      return {
        folders: albums.map((m) => ({
          folder_id: 1,
          path: `${path}/${m.title} (${m.year})`,
          name: `${m.title} (${m.year})`,
          files: m.tracks.length,
          read_only: false,
        })),
        files: 0,
      }
    },
  ],
  [
    /^\/api\/libraries\/1\/files\/editor\/selection$/,
    'POST',
    (b) => {
      const ask = b as { album_keys?: number[]; folders?: { path: string }[] }
      const albums = new Set<number>((ask.album_keys ?? []).map((k) => k - 200))
      for (const f of ask.folders ?? []) MUSIC.forEach((m, i) => `${m.artist}/${m.title} (${m.year})`.startsWith(f.path) && albums.add(i))
      return { files: [...albums].flatMap((a) => MUSIC[a].tracks.map((_t, n) => editorFile(a, n))), more: false, unread: 0 }
    },
  ],
  [
    /^\/api\/libraries\/1\/files\/editor\/fill$/,
    'POST',
    (b) => {
      // What the library knows: a second genre, whose song the third one
      // covers, the artist's MusicBrainz ID and the owner's ratings of some tracks.
      const ids = (b as { file_ids?: number[] }).file_ids ?? []
      return {
        files: ids.map((id) => {
          const a = Math.floor(id / 100)
          const n = (id % 100) - 1
          return {
            file_id: id,
            values: {
              genre: [MUSIC[a]?.genre ?? 'Pop', 'Indie'],
              musicbrainz_artistid: `5c2d${a}e4f-8a1b-4c3d-9e2f-${String(2000 + a).padStart(12, '0')}`,
              ...(n === 2 ? { originalartist: 'Stationary Pebbles' } : {}),
              ...(n % 2 === 0 ? { rating: String(60 + (n % 5) * 10) } : {}),
            },
          }
        }),
        fields: ['title', 'date', 'genre', 'originalartist', 'musicbrainz_artistid', 'rating'],
        identity: ['title', 'musicbrainz_artistid'],
      }
    },
  ],
  // Settings → humpback.network (and Get started's network step): taking part, through the buoy.
  [
    /^\/api\/federation\/open$/,
    'GET',
    () => ({
      on: true,
      can: true,
      container: true,
      through_buoy: true,
      buoy: 'buoy.humpback.network',
      buoy_address: 'buoy://buoy.humpback.network/de7edd73c25f3c175e7740582a777b0b',
      waiting: { addresses: [], problem: null },
      known: 0,
      servers: [],
      agreed: 0,
      established: 0,
      trial: false,
      mb_a_day: 1000,
      used_mb: 0,
      requests_a_day: 50000,
      used_requests: 0,
    }),
  ],
  // Settings → Services: how much each was asked in the last 30 days.
  [
    /^\/api\/admin\/services\/use$/,
    'GET',
    () => [
      { service: 'musicbrainz', requests: 48_211, bytes: 310_000_000, last_at: new Date(Date.now() - 40_000).toISOString() },
      { service: 'wikipedia', requests: 2_410, bytes: 41_000_000, last_at: new Date(Date.now() - 3_600_000).toISOString() },
      { service: 'coverartarchive', requests: 912, bytes: 1_200_000_000, last_at: new Date(Date.now() - 7_200_000).toISOString() },
    ],
  ],
  // Settings → Services → Artwork: the sources that need no key.
  [/^\/api\/admin\/cover-sources$/, 'GET', () => ({ deezer: true, itunes: false, coverartarchive: true, search: true, upload: true })],
  // Settings → humpback.network → Sharing: a paired server's people, and who it's shared with.
  [/^\/api\/federation\/pairings\/1\/people$/, 'GET', () => ({ listed: true, people: ['anna', 'Bob', 'carl'] })],
  [/^\/api\/federation\/pairings\/1\/grants$/, 'GET', () => []],
  // Settings → humpback.network → General: this server, and those it's paired with.
  [
    /^\/api\/federation$/,
    'GET',
    () => ({
      name: "Alex's Humpback",
      address: 'https://music.example.org',
      key_id: 'k3f9a2c7d1e84b6f0a5c9e2d7b3f1a8c',
      reachable: true,
      peers: [
        {
          id: 1,
          name: 'Sam’s Humpback',
          address: 'https://sam.example.org',
          key_id: 'b'.repeat(32),
          invited: true,
          requests_per_hour: 600,
          stream_mb_per_day: 2000,
          created_at: new Date(Date.now() - 86_400_000).toISOString(),
          key_changed_at: null,
          last_heard_at: new Date(Date.now() - 36 * 60_000).toISOString(),
          last_reached_at: null,
          reply_ms: 304,
          offer: { analysis: 97_462, said: 21_380, texts: 8_204, dials: 2, gigs: 100, figures: 2, pictures: 1_000, people: 4 },
          exchange: ['analysis', 'said', 'texts', 'pictures'].map((kind, n) => ({
            kind,
            take: true,
            give: false,
            offered: 5000,
            held: 1200,
            taken_at: new Date().toISOString(),
            checked: 0,
            mismatches: 0,
            stopped_at: null,
            problem: null,
            looked_at: new Date().toISOString(),
            to_ask: n === 1 ? 4_210 : 0,
          })),
        },
      ],
      invites: [],
      shared_with: 1,
      most_people: 20,
      has_library: true,
    }),
  ],
  // Edit → Tags → History: what's been written to the files.
  [
    /^\/api\/libraries\/1\/files\/changes$/,
    'GET',
    () => {
      const at = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString()
      const set = (id: number, description: string, h: number, total: number, user = 'Alex') => ({
        id,
        kind: 'edit',
        description,
        status: 'applied',
        error: null,
        user,
        created_at: at(h),
        applied_at: at(h),
        total,
        counts: { applied: total },
        undoable: total,
        changes: [],
      })
      return [
        { ...set(31, 'Written automatically: genres, labels, release dates (412 files)', 2, 1036), user: null },
        set(30, `${MUSIC[0].artist} · ${MUSIC[0].title}: MusicBrainz release`, 26, 84),
        set(29, 'Original artists of covers', 50, 7),
        set(28, `Lyrics for ${MUSIC[3].title}`, 75, 11),
      ]
    },
  ],
)
{
  // Settings → Metadata: what's taken in, and what's written into the files.
  const all = ['never', 'fill', 'suggest', 'replace']
  const albumFields = ['genres', 'dates', 'labels', 'release_types', 'original_artists']
  const rules = Object.fromEntries(
    [...albumFields, 'countries', 'band_members', 'identity'].map((f) => [f, f === 'identity' ? 'suggest' : 'fill']),
  )
  const choices = Object.fromEntries(
    ['own', 'friends', 'network'].map((source) => [
      source,
      Object.fromEntries(
        [...albumFields, 'countries', 'band_members', 'identity'].map((f) => [
          f,
          f === 'identity' ? ['never', 'suggest'] : albumFields.includes(f) ? all : ['never', 'fill'],
        ]),
      ),
    ]),
  )
  let writing = {
    when: 'after',
    every: 'week',
    weekday: 6,
    hour: 3,
    tz: 'Europe/Stockholm',
    fields: {
      date: 'fill',
      genre: 'fill',
      label: 'fill',
      musicbrainz_albumtype: 'fill',
      originalartist: 'fill',
      musicbrainz_originalartistid: 'fill',
      rating: 'overwrite',
    },
    can: ['date', 'genre', 'label', 'musicbrainz_albumtype', 'originalartist', 'musicbrainz_originalartistid', 'rating'],
    tag_editing: true,
    last: { at: new Date(Date.now() - 2 * 3600_000).toISOString(), set_id: 12, changes: 1240 },
  }
  routes.push(
    [
      /^\/api\/metadata$/,
      'GET',
      () => ({
        has_library: true,
        start: 'add',
        own: rules,
        friends: rules,
        network: Object.fromEntries(Object.keys(rules).map((f) => [f, 'never'])),
        choices,
        applied: { genres: 812, dates: 640, labels: 590, release_types: 1204, original_artists: 37 },
        applied_at: new Date(Date.now() - 3600_000).toISOString(),
        open: {},
        held: 1312,
        given: 0,
        waiting: 0,
        passed_days: 0,
        servers: [],
      }),
    ],
    [/^\/api\/metadata\/suggestions\/groups$/, 'GET', () => []],
    [/^\/api\/metadata\/suggestions$/, 'GET', () => ({ total: 0, items: [] })],
    [/^\/api\/libraries\/1\/files\/writing$/, 'GET', () => writing],
    [
      /^\/api\/libraries\/1\/files\/writing$/,
      'PUT',
      (b) => {
        writing = { ...writing, ...(b as object) }
        return writing
      },
    ],
  )
}
routes.push(...exploreRoutes, ...myLibraryRoutes)
const realFetch = window.fetch
window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
  const req = input instanceof Request ? input : new Request(input, init)
  const url = new URL(req.url, location.href)
  if (!url.pathname.startsWith('/api/')) return realFetch(input, init)
  const body =
    req.method === 'GET' || req.method === 'DELETE'
      ? null
      : await req
          .clone()
          .json()
          .catch(() => null)
  if (url.pathname === '/api/libraries/1/library/tracks') {
    const o = Number(url.searchParams.get('offset') ?? 0),
      l = Number(url.searchParams.get('limit') ?? 100),
      total = 4812
    return new Response(
      JSON.stringify({
        items: Array.from({ length: Math.max(0, Math.min(l, total - o)) }, (_, k) => row(o + k)),
        total,
        offset: o,
        limit: l,
        formats: o ? [] : ['flac', 'mp3'],
      }),
      { headers: { 'Content-Type': 'application/json' } },
    )
  }
  for (const [re, method, fn] of routes)
    if (re.test(url.pathname) && method === req.method) {
      const out = fn(body, url)
      return out === null
        ? new Response(null, { status: 204 })
        : new Response(JSON.stringify(out), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
  if (DEMO && req.method === 'GET') console.warn('demo: nothing for', url.pathname)
  // The demo: a change asked for is taken (and forgotten on reload), whatever it was.
  if (DEMO && req.method !== 'GET')
    return new Response(JSON.stringify(body ?? {}), { status: 200, headers: { 'Content-Type': 'application/json' } })
  return new Response(JSON.stringify({ detail: DEMO ? 'This needs a real server.' : 'mocked away' }), {
    status: 404,
    headers: { 'Content-Type': 'application/json' },
  })
}
localStorage.setItem('humpback-play-mode', '1')
if (DEMO) {
  // The page asked for (the site sends every address here), Play's home at the top.
  if (location.pathname === '/' || !/^\/(play|library|settings|history|gigs|profile|mini)/.test(location.pathname))
    history.replaceState(null, '', '/play')
} else {
  const page = location.pathname
  history.replaceState(null, '', new URLSearchParams(location.search).get('at') ?? '/play')
  // (A reload, Vite's own included, comes back here, mocked.)
  window.addEventListener('beforeunload', () =>
    history.replaceState(null, '', `${page}?at=${encodeURIComponent(location.pathname + location.search)}`),
  )
}
await import('../../src/main')
if (DEMO) {
  // Saying what it is: a line above the app, in the page, so it's never on top of anything.
  const note = document.createElement('a')
  note.href = 'https://gethumpback.app'
  note.textContent = 'Demo · made-up music, nothing saved · gethumpback.app'
  note.setAttribute(
    'style',
    'display:block;padding:calc(3px + env(safe-area-inset-top)) 12px 3px;text-align:center;font:600 12px/1.6 system-ui,sans-serif;background:#f2ad45;color:#1c1d21;text-decoration:none',
  )
  document.body.prepend(note)
}
