/**
 * Explore's side of the mocked API (mocks.tsx), for the demo and screenshots: years of made-up
 * listening to the made-up library (music.ts), gigs coming up by its bands at made-up venues,
 * ratings, connections and the library's numbers. Dates are counted back from today, so the
 * demo always looks lived in.
 */
import { ALBUMS as MUSIC, ARTISTS } from './music'
import type { Turns } from '../../src/api/parties'

type Route = [RegExp, string, (body: unknown, url: URL) => unknown]

const N = MUSIC.length
const DAY = 86_400_000
/** The same "random" numbers every time (so the demo doesn't change on a reload). */
const noise = (k: number) => {
  const x = Math.sin(k * 12.9898) * 43758.5453
  return x - Math.floor(x)
}
const iso = (d: Date) => d.toISOString()
const ymd = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
const today = () => {
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  return d
}
const thumb = (name: string, round = false) => `/cover/${name}${round ? '?round' : ''}`

/** Listens on a day, `ago` days back: more at weekends, a slow drift, some noise. */
const listensOn = (ago: number) => {
  const d = new Date(today().getTime() - ago * DAY)
  const weekend = d.getDay() === 0 || d.getDay() === 6 ? 1.5 : 1
  return Math.round((28 + 14 * Math.sin(ago / 40) + 20 * noise(ago)) * weekend)
}
const FIRST_YEAR = 2015
const TOTAL = 18_432

/** The listens, newest first: one every few minutes in the evenings, going round the library. */
function listen(i: number) {
  const now = Date.now()
  const at = new Date(now - i * 4.2 * 60_000 - Math.floor(i / 40) * 15 * 3_600_000)
  const a = (i * 7 + Math.floor(i / 5)) % N
  const album = MUSIC[a]
  return {
    id: 900_000 - i,
    listened_at: iso(at),
    source: i % 5 === 0 ? ('lastfm' as const) : ('plex' as const),
    artist_name: album.artist,
    album_name: album.title,
    track_name: album.tracks[i % album.tracks.length],
    duplicate: false,
    client: i % 5 === 0 ? null : i % 3 ? 'Humpback' : 'Plexamp',
    network: i % 5 === 0 ? null : ('lan' as const),
    location: null,
  }
}

const VENUES: [string, string, string, number][] = [
  ['The Lantern Room', 'Bristol', 'GB', 12],
  ['Riverside Hall', 'Gothenburg', 'SE', 4],
  ['Kettle Works', 'Manchester', 'GB', 210],
  ['The Old Tram Depot', 'Copenhagen', 'DK', 320],
  ['Harbour Lights Festival', 'Aarhus', 'DK', 300],
  ['Glasshouse', 'Oslo', 'NO', 290],
]
function show(k: number) {
  const a = (k * 5 + 3) % N
  const [venue, city, country, km] = VENUES[k % VENUES.length]
  const day = new Date(today().getTime() + (6 + k * 11) * DAY)
  const festival = venue.includes('Festival')
  const artists = [{ name: ARTISTS[a], headliner: true, library_id: 1, item_key: 100 + a }]
  if (festival) artists.push({ name: ARTISTS[(a + 4) % N], headliner: false, library_id: 1, item_key: 100 + ((a + 4) % N) })
  return {
    id: 7000 + k,
    ids: [7000 + k],
    source: 'ticketmaster',
    sources: ['ticketmaster'],
    starred: k === 1,
    got_ticket: k === 0,
    first_seen_at: iso(new Date(today().getTime() - (k + 1) * 3 * DAY)),
    is_new: k === 2,
    hidden: false,
    tickets: [],
    name: festival ? venue : `${ARTISTS[a]} at ${venue}`,
    festival,
    start_date: ymd(day),
    start_time: festival ? null : '20:00',
    end_date: festival ? ymd(new Date(day.getTime() + 2 * DAY)) : null,
    status: 'onsale',
    venue,
    city,
    region: null,
    country,
    distance_km: km,
    ticket_url: null,
    seller: null,
    page_url: null,
    price_min: 24 + k * 3,
    price_max: null,
    currency: country === 'GB' ? 'GBP' : country === 'SE' ? 'SEK' : country === 'NO' ? 'NOK' : 'DKK',
    artists,
    performers: artists,
    playlist_id: null,
  }
}

const RATED = Array.from({ length: 36 }, (_, i) => {
  const a = (i * 3) % N
  const kind = (['track', 'album', 'artist'] as const)[i % 3]
  const album = MUSIC[a]
  return {
    item_key: kind === 'track' ? 5000 + a : kind === 'album' ? 200 + a : 100 + a,
    kind,
    title: kind === 'track' ? album.tracks[i % album.tracks.length] : kind === 'album' ? album.title : album.artist,
    subtitle: kind === 'artist' ? null : album.artist,
    thumb: kind === 'artist' ? thumb(album.artist, true) : thumb(album.title),
    user_rating: [10, 8, 9, 6, 10, 7][i % 6],
    rated_at: iso(new Date(Date.now() - i * 2.5 * DAY)),
    link_key: kind === 'track' ? 200 + a : null,
    undoable: false,
  }
})

const GENRES = [...new Set(MUSIC.map((a) => a.genre))]
const years = () => Array.from({ length: new Date().getFullYear() - FIRST_YEAR + 1 }, (_, k) => FIRST_YEAR + k)
/** Shares that drift across the years (each year's add up to 1). */
function drifting(names: string[], seed: number) {
  const ys = years()
  const raw = names.map((_, n) => ys.map((_, y) => 0.3 + noise(seed + n * 31 + y) + (n % 3 === y % 3 ? 0.6 : 0)))
  const sums = ys.map((_, y) => raw.reduce((s, r) => s + r[y], 0))
  return names.map((name, n) => ({ name, shares: raw[n].map((v, y) => Math.round((v / sums[y]) * 1000) / 1000) }))
}

const PLACES: [string, string, number][] = [
  ['GB', 'EU', 9120],
  ['SE', 'EU', 3410],
  ['NO', 'EU', 820],
  ['DE', 'EU', 640],
  ['NL', 'EU', 410],
  ['ES', 'EU', 380],
  ['US', 'NA', 300],
  ['JP', 'AS', 120],
]

export const exploreRoutes: Route[] = [
  [/^\/api\/notifications$/, 'GET', () => ({ items: [], unread: 0 })],
  [/^\/api\/libraries\/1\/artwork\/jobs$/, 'GET', () => []],
  [
    /^\/api\/stats\/activity$/,
    'GET',
    (_, url) => {
      const range = url.searchParams.get('range') ?? '30d'
      const days = { '7d': 7, '30d': 30, '365d': 365 }[range]
      const heatmap = Array.from({ length: 7 }, (_, d) =>
        Array.from({ length: 24 }, (_, h) => {
          const evening = h >= 18 && h <= 23 ? 3 : h >= 7 && h <= 9 ? 1.6 : h < 7 ? 0.1 : 1
          return Math.round((d >= 5 ? 1.4 : 1) * evening * (6 + 10 * noise(d * 24 + h)))
        }),
      )
      if (days && days <= 30) {
        const points = Array.from({ length: days }, (_, k) => {
          const ago = days - 1 - k
          return { start: ymd(new Date(today().getTime() - ago * DAY)), listens: listensOn(ago) }
        })
        return { bucket: 'day', points, heatmap }
      }
      if (days) {
        const points = Array.from({ length: 52 }, (_, k) => {
          const ago = (51 - k) * 7
          const sum = Array.from({ length: 7 }, (_, d) => listensOn(ago + d)).reduce((s, n) => s + n, 0)
          return { start: ymd(new Date(today().getTime() - (ago + 6) * DAY)), listens: sum }
        })
        return { bucket: 'week', points, heatmap }
      }
      const now = new Date()
      const months = (now.getFullYear() - FIRST_YEAR) * 12 + now.getMonth() + 1
      const points = Array.from({ length: months }, (_, k) => ({
        start: ymd(new Date(FIRST_YEAR, k, 1)),
        listens: Math.round(600 + 500 * noise(k) + 250 * Math.sin(k / 9)),
      }))
      return { bucket: 'month', points, heatmap }
    },
  ],
  [
    /^\/api\/stats\/on-this-day$/,
    'GET',
    () => {
      const now = new Date()
      return {
        date: ymd(now),
        years: [1, 3, 5, 8].map((back, k) => {
          const a = (k * 6 + 2) % N
          const album = MUSIC[a]
          return {
            year: now.getFullYear() - back,
            listens: 42 - k * 7,
            artists: [0, 1, 2].map((j) => {
              const b = (a + j * 4) % N
              return { name: ARTISTS[b], listens: 14 - j * 4, item_key: 100 + b, thumb: thumb(ARTISTS[b], true) }
            }),
            tracks: [0, 1, 2].map((j) => ({ name: album.tracks[j % album.tracks.length], artist: album.artist, listens: 4 - j })),
            album: album.title,
            album_item_key: 200 + a,
            album_thumb: thumb(album.title),
            gigs:
              k === 2 ? [{ id: 31, artists: [ARTISTS[(a + 1) % N]], venue: 'Kettle Works', city: 'Manchester', setlist_url: null }] : [],
          }
        }),
      }
    },
  ],
  [
    /^\/api\/live\/shows$/,
    'GET',
    () => {
      const shows = Array.from({ length: 8 }, (_, k) => show(k))
      const count = (key: (s: ReturnType<typeof show>) => string) =>
        Object.entries(shows.reduce<Record<string, number>>((m, s) => ({ ...m, [key(s)]: (m[key(s)] ?? 0) + 1 }), {}))
      return {
        shows,
        artists: count((s) => s.artists[0].name).map(([name, n]) => ({ name, shows: n })),
        venues: count((s) => s.venue).map(([name, n]) => ({ name, city: VENUES.find((v) => v[0] === name)?.[1] ?? null, shows: n })),
        hidden: [],
      }
    },
  ],
  [/^\/api\/live\/listened$/, 'GET', () => ({ listened_artists: 18 })],
  [
    /^\/api\/libraries\/1\/ratings$/,
    'GET',
    (_, url) => {
      const kind = url.searchParams.get('kind')
      const offset = Number(url.searchParams.get('offset') ?? 0)
      const limit = Number(url.searchParams.get('limit') ?? 50)
      const items = RATED.filter((r) => !kind || r.kind === kind)
      return { items: items.slice(offset, offset + limit), total: items.length }
    },
  ],
  [
    /^\/api\/status\/connections$/,
    'GET',
    () => [
      { name: 'Plex', group: 'yours', state: 'ok', subtitle: 'Home · 4,812 tracks', link: '/settings/library' },
      { name: 'Last.fm', group: 'yours', state: 'ok', subtitle: 'Scrobbling as alex', link: '/settings/scrobbling' },
      { name: 'ListenBrainz', group: 'yours', state: 'off', subtitle: 'Not connected', link: '/settings/scrobbling' },
      { name: 'MusicBrainz', group: 'instance', state: 'ok', subtitle: 'Matching artists' },
      { name: 'Ticketmaster', group: 'instance', state: 'ok', subtitle: 'Gigs near you', usage: 0.12 },
    ],
  ],
  [
    /^\/api\/libraries\/1\/library\/stats$/,
    'GET',
    () => {
      const now = new Date()
      const months = (now.getFullYear() - 2019) * 12 + now.getMonth() + 1
      const growth = Array.from({ length: months }, (_, k) => {
        const share = (k + 1) / months
        return {
          month: ymd(new Date(2019, k, 1)).slice(0, 7),
          artists: Math.round(ARTISTS.length * share),
          albums: Math.round(N * share),
          tracks: Math.round(4812 * share ** 1.2),
        }
      })
      const decades = [...new Set(MUSIC.map((a) => Math.floor(a.year / 10) * 10))]
        .sort()
        .map((decade) => ({ decade, albums: MUSIC.filter((a) => Math.floor(a.year / 10) * 10 === decade).length }))
      return { artists: ARTISTS.length, albums: N, tracks: 4812, growth, decades, undated_albums: 0 }
    },
  ],
  [
    /^\/api\/listens\/summary$/,
    'GET',
    () => ({
      total: TOTAL,
      first_at: iso(new Date(FIRST_YEAR, 2, 14, 21, 4)),
      last_at: listen(0).listened_at,
      by_source: { lastfm: 14_120, plex: TOTAL - 14_120 },
    }),
  ],
  [
    /^\/api\/listens$/,
    'GET',
    (_, url) => {
      const offset = Number(url.searchParams.get('offset') ?? 0)
      const limit = Number(url.searchParams.get('limit') ?? 50)
      return { items: Array.from({ length: Math.max(0, Math.min(limit, TOTAL - offset)) }, (_, k) => listen(offset + k)), total: TOTAL }
    },
  ],
  [
    /^\/api\/stats\/taste$/,
    'GET',
    () => {
      const ys = years()
      const decades = [...new Set(MUSIC.map((a) => `${Math.floor(a.year / 10) * 10}s`))].sort()
      return {
        years: ys,
        listens: ys.map((_, y) => Math.round(1400 + 900 * noise(y + 5) + y * 60)),
        genres: drifting(GENRES, 3),
        genre_matched: ys.map(() => 0.92),
        decades: drifting(decades, 11),
        decade_matched: ys.map(() => 0.96),
        median_release: ys.map((y, k) => 1994 + Math.round(k * 0.8 + 3 * noise(y))),
      }
    },
  ],
  [
    /^\/api\/stats\/places$/,
    'GET',
    () => {
      const located = PLACES.reduce((s, p) => s + p[2], 0)
      return {
        countries: PLACES.map(([country_code, continent_code, listens]) => ({
          country_code,
          continent_code,
          listens,
          listening_ms: listens * 225_000,
        })),
        located,
        total: TOTAL,
        attribution: 'Made-up places, for the demo',
      }
    },
  ],
]

/** The rest of the stats overview (Play's mock has its top lists): the period's totals, the one
 * before for comparison, the streaks and when listening began. */
export function overviewTotals(url: URL) {
  const range = url.searchParams.get('range') ?? '30d'
  const days = { '7d': 7, '30d': 30, '365d': 365 }[range] ?? null
  const span = days ?? Math.round((Date.now() - new Date(FIRST_YEAR, 2, 14).getTime()) / DAY)
  const sum = (from: number, n: number) => Array.from({ length: n }, (_, k) => listensOn(from + k)).reduce((s, x) => s + x, 0)
  const totals = (listens: number) => ({
    listens,
    listening_ms: listens * 228_000,
    artists: Math.min(ARTISTS.length, 6 + Math.round(listens / 60)),
    tracks: Math.round(listens * 0.55),
  })
  const listens = days ? sum(0, days) : TOTAL
  return {
    period: {
      key: range,
      start: days ? iso(new Date(today().getTime() - (days - 1) * DAY)) : null,
      end: iso(new Date()),
      previous_start: days ? iso(new Date(today().getTime() - (2 * days - 1) * DAY)) : null,
    },
    totals: totals(listens),
    previous: days ? totals(sum(days, days)) : null,
    new_artists: days ? Math.max(1, Math.round(span / 30)) : ARTISTS.length,
    current_streak: 23,
    longest_streak: 61,
    first_listen_at: iso(new Date(FIRST_YEAR, 2, 14, 21, 4)),
  }
}

/** A top list's place last period (some up, some down, one new) and its listening time. */
export const moved = (i: number, listens: number) => ({
  listening_ms: listens * 228_000,
  previous_rank: i === 3 ? null : Math.max(1, i + 1 + ((i % 3) - 1) * 2),
})

const skipped = (k: number) => {
  const a = (k * 5 + 1) % N
  const album = MUSIC[a]
  return {
    item_key: 5000 + a,
    name: album.tracks[(k + 2) % album.tracks.length],
    artist: album.artist,
    thumb: thumb(album.title),
    skips: 9 - k,
    plays: 14 - k,
  }
}
exploreRoutes.push(
  [/^\/api\/stats\/skips$/, 'GET', () => ({ threshold: 0.5, watching: true, items: Array.from({ length: 6 }, (_, k) => skipped(k)) })],
  [
    /^\/api\/stats\/skip-rate$/,
    'GET',
    () => ({
      threshold: 0.5,
      watching: true,
      skips: 212,
      plays: 1486,
      min_plays: 10,
      artists: Array.from({ length: 4 }, (_, k) => {
        const a = (k * 7 + 4) % N
        return { item_key: 100 + a, name: ARTISTS[a], artist: null, thumb: thumb(ARTISTS[a], true), skips: 18 - k * 3, plays: 40 - k * 4 }
      }),
    }),
  ],
  [/^\/api\/stats\/missing-artists\/choices$/, 'GET', () => []],
)

/** Gigs set up: a place, the radius, the artists followed, a source with a key. */
export const liveSettings = () => ({
  place_name: 'Bristol, England',
  latitude: 51.45,
  longitude: -2.59,
  radius_km: 350,
  top_percent: 25,
  period_months: 12,
  listened_artists: 18,
  followed_artists: 9,
  refresh_status: 'done',
  refresh_error: null,
  refreshed_at: iso(new Date(Date.now() - 5 * 3_600_000)),
  refresh_available_at: null,
  source_ready: true,
  sources: ['ticketmaster'],
  datathistle_at: null,
  datathistle_error: null,
})

const CITIES: Record<string, string[]> = {
  GB: ['Bristol', 'London', 'Manchester'],
  SE: ['Gothenburg', 'Stockholm'],
  NO: ['Oslo'],
  DE: ['Berlin', 'Hamburg'],
  NL: ['Amsterdam'],
  ES: ['Barcelona'],
  US: ['New York'],
  JP: ['Tokyo'],
}
exploreRoutes.push([
  /^\/api\/stats\/places\/detail$/,
  'GET',
  (_, url) => {
    const country = url.searchParams.get('country')
    const continent = url.searchParams.get('continent')
    const places = PLACES.filter(([c, cont]) => (country ? c === country : continent ? cont === continent : true))
    const listens = places.reduce((s, p) => s + p[2], 0)
    const top = (k: number) => {
      const a = (k * 4 + listens) % N
      return { a, share: Math.round(listens * (0.12 - k * 0.015)) }
    }
    return {
      listens,
      listening_ms: listens * 225_000,
      top_artists: Array.from({ length: 5 }, (_, k) => {
        const { a, share } = top(k)
        return { name: ARTISTS[a], artist: null, listens: share, ...moved(k, share), item_key: 100 + a, thumb: thumb(ARTISTS[a], true) }
      }),
      top_tracks: Array.from({ length: 5 }, (_, k) => {
        const { a, share } = top(k + 2)
        const album = MUSIC[a]
        return {
          name: album.tracks[k % album.tracks.length],
          artist: album.artist,
          listens: Math.round(share / 4),
          ...moved(k, Math.round(share / 4)),
          item_key: 200 + a,
          track_item_key: 5000 + a,
          artist_item_key: 100 + a,
          thumb: thumb(album.title),
        }
      }),
      cities: places.flatMap(([c, , n]) => (CITIES[c] ?? []).map((name, k) => ({ name, listens: Math.round(n / (k + 1.6)) }))),
    }
  },
])

exploreRoutes.push(
  // (No calendar yet: the demo can't hand out one that works.)
  [/^\/api\/live\/calendar$/, 'GET', () => ({ exists: false, created_at: null, url: null })],
  [/^\/api\/live\/feeds$/, 'GET', () => []],
  [/^\/api\/libraries\/1\/playlists\/other$/, 'GET', () => []],
)

// --- Server stats: made-up people playing the made-up library, on documentation addresses ---

const LISTENERS = ['alex', 'robin', 'kim', 'sasha', 'jo', 'ellis']
/** Who plays what (an album of the library, its first track), how, and from where. */
const PLAYERS: [number, number, string, boolean, string | null, string | null, string, string | null, string | null][] = [
  // [who, album, player, paused, target, codec of the file, address, place, country]
  [0, 0, 'Humpback for desktop · macOS', false, null, 'FLAC 24-bit/96 kHz', '192.168.1.24', null, null],
  [1, 3, 'Humpback for iPhone', false, 'AAC 256 kbps', 'FLAC 16-bit/44.1 kHz', '203.0.113.7', 'Gothenburg, Sweden', 'SE'],
  [2, 5, 'Firefox · Windows', true, 'CD quality (FLAC 16-bit/44.1 kHz)', 'FLAC 24-bit/192 kHz', '2001:db8:21:7::3f', 'Oslo, Norway', 'NO'],
  [3, 7, 'Substreamer', false, 'MP3 192 kbps', 'FLAC 16-bit/44.1 kHz', '198.51.100.200', 'Copenhagen, Denmark', 'DK'],
]
const RATE: Record<string, number> = {
  'AAC 256 kbps': 256,
  'CD quality (FLAC 16-bit/44.1 kHz)': 1010,
  'MP3 192 kbps': 192,
}
const startedAt = Date.now()

function playingNow() {
  return PLAYERS.map(([who, a, client, paused, target, file, address, place, country], k) => {
    const album = MUSIC[a % N]
    const length = 180_000 + Math.round(noise(k + 3) * 180_000)
    const at = (Math.round(noise(k + 9) * length * 0.6) + (paused ? 0 : Date.now() - startedAt)) % length
    return {
      user_id: who + 1,
      username: LISTENERS[who],
      thumb_url: null,
      player: `player-${k}`,
      library_id: 1,
      item_key: 5000 + a,
      title: album.tracks[0],
      artist: album.artist,
      album: album.title,
      year: album.year,
      thumb: thumb(album.title),
      state: paused ? 'paused' : 'playing',
      position_ms: at,
      duration_ms: length,
      quality: target
        ? { original: false, text: target, source: file, kbps: RATE[target] ?? 256 }
        : { original: true, text: file ?? 'FLAC', source: null, kbps: 2840 },
      client,
      subsonic: client === 'Substreamer',
      address,
      network: place ? 'wan' : 'lan',
      location: place ?? 'Local network',
      country_code: country,
    }
  })
}

/** The span asked for (as the server makes it: its step, its points): busier in the evening. */
const HISTORY_SPANS: Record<string, [number, number]> = { '5m': [1, 5], '1h': [1, 60], '8h': [5, 96], '24h': [5, 288], '7d': [60, 168] }
function serverHistory(span: string | null) {
  const [minutes, count] = HISTORY_SPANS[span ?? '24h'] ?? HISTORY_SPANS['24h']
  const step = minutes * 60_000
  const end = new Date(Math.floor(Date.now() / step) * step)
  const at = Array.from({ length: count }, (_, i) => new Date(end.getTime() - (count - 1 - i) * step))
  const evening = (d: Date) => Math.max(0, Math.sin(((d.getHours() + d.getMinutes() / 60 - 14) / 24) * Math.PI * 2))
  return {
    at: at.map(iso),
    cpu: at.map((d, i) => Math.round((8 + evening(d) * 18 + noise(i) * 7 + (i % 72 === 30 && minutes === 5 ? 40 : 0)) * 10) / 10),
    memory: at.map((d, i) => Math.round((6.0 + evening(d) * 0.9 + noise(i + 500) * 0.15) * 1e9)),
    memory_total: 16e9,
    mbps: at.map((d, i) => Math.round((0.6 + evening(d) * 8 + noise(i + 900) * 1.4) * 100) / 100),
  }
}

const topListeners = (period: string | null) => {
  const scale = { today: 0.12, '7': 1, '30': 4.2, all: 120 }[period ?? '7'] ?? 1
  return LISTENERS.map((username, who) => {
    const scrobbles = Math.round((420 - who * 62 + noise(who + 40) * 40) * scale)
    return {
      user_id: who + 1,
      username,
      thumb_url: null,
      scrobbles,
      hours: Math.round(scrobbles * 0.066 * 10) / 10,
      sent: Math.round(scrobbles * (who % 2 ? 9e6 : 35e6)),
      top_artist: ARTISTS[(who * 3) % N],
      top_artist_share: [0.23, 0.41, 0.12, 0.33, 0.58, 0.19][who % 6],
    }
  })
}

exploreRoutes.push(
  [
    /^\/api\/server-stats$/,
    'GET',
    () => {
      const playing = playingNow()
      const kbps = playing.filter((p) => p.state !== 'paused').reduce((sum, p) => sum + p.quality.kbps, 0) + 2 * 256
      return {
        playing,
        links: [
          {
            id: 1,
            kind: 'tape',
            title: 'For the long drive',
            subtitle: null,
            maker_id: 1,
            maker: 'alex',
            maker_thumb_url: null,
            listening: 2,
            countries: ['DE', 'SE'],
            quality: '256',
            sent_today: 310_000_000,
            bandwidth_mb: 2000,
            plays: 14,
          },
        ],
        cores: 8,
        cpu: 14.2,
        memory: 6_400_000_000,
        memory_total: 16e9,
        streams: playing.filter((p) => p.state !== 'paused').length + 2,
        kbps,
        sent_today: 4_200_000_000,
        parts: [
          { part: 'web', cpu: 4.1, memory: 620_000_000 },
          { part: 'worker', cpu: 1.8, memory: 410_000_000 },
          { part: 'analyser', cpu: 38.5, memory: 1_900_000_000, note: '412' },
          { part: 'database', typical_ms: 1.6, slow_ms: 6.4, connections: 7, connections_max: 100 },
          { part: 'media', typical_ms: 11, slow_ms: 66, files_open: 3 },
          { part: 'cloudflare', requests: 1204, note: 'ARN', tunnel: true, connections: 4, through_today: 2_400_000_000 },
        ],
        tailscale: { state: 'Running', online: 4, devices: 7, relay: 'sto', funnel: true, sent: 9_800_000_000, sent_today: 1_300_000_000 },
      }
    },
  ],
  [/^\/api\/server-stats\/streams$/, 'GET', () => ({ streams: 5 })],
  [
    /^\/api\/libraries\/\d+\/sonic$/,
    'GET',
    () => ({
      available: true,
      analysed: true,
      imported_at: new Date().toISOString(),
      tracks: 4812,
      matched: 4570,
      in_file: 4570,
      unreadable: 0,
      problem: null,
      dials: ['heavy', 'energy'],
      own_dials: [],
      tuner_hidden: [],
      dial_words: {},
    }),
  ],
  [/^\/api\/sonic\/analyser\/models$/, 'GET', () => []],
  [
    /^\/api\/sonic\/analyser$/,
    'GET',
    () => ({
      level: 'thorough',
      quick_first: true,
      jobs: null,
      on: true,
      looked_at: new Date().toISOString(),
      levels: { quick: 3150, thorough: 1420 },
      first: 900,
      tracks: 4812,
      benchmark: null,
      problem: null,
    }),
  ],
  [/^\/api\/server-stats\/history$/, 'GET', (_b, url) => serverHistory(url.searchParams.get('span'))],
  [/^\/api\/server-stats\/top$/, 'GET', (_b, url) => topListeners(url.searchParams.get('period'))],
  [
    /^\/api\/libraries\/1\/quiz\/kinds$/,
    'GET',
    () => [
      { kind: 'members', have: 41, need: 4 },
      { kind: 'album_year', have: N, need: 8 },
      { kind: 'lyrics', have: 3, need: 8 },
      { kind: 'country', have: 8, need: 4 },
      { kind: 'started', have: 36, need: 4 },
      { kind: 'cover', have: N, need: 8 },
      { kind: 'number_one', have: 0, need: 12 },
    ],
  ],
  [/^\/api\/libraries\/1\/quiz$/, 'POST', (body) => quizGame(body as { level: QuizLevel } & Partial<Turns>)],
  [/^\/api\/quiz\/\d+\/answers$/, 'POST', (body) => quizAnswer(body as { question: number; choice: number | null; ms: number })],
  [/^\/api\/quiz\/leaderboard$/, 'GET', () => quizScores],
  [/^\/api\/libraries\/1\/six-degrees$/, 'GET', () => ({ have: 214, need: 50 })],
  [/^\/api\/libraries\/1\/six-degrees$/, 'POST', (body) => degreesGame((body ?? {}) as Partial<Turns>)],
  [/^\/api\/parties$/, 'GET', () => parties],
  [/^\/api\/six-degrees\/\d+\/moves$/, 'POST', (body) => degreesMove((body as { artist: number | null }).artist)],
  [/^\/api\/six-degrees\/\d+\/undo$/, 'POST', () => degreesUndo()],
  [/^\/api\/six-degrees\/\d+\/give-up$/, 'POST', () => degreesEnd('gave_up')],
  [/^\/api\/six-degrees\/leaderboard$/, 'GET', () => degreesScores],
)

// Six degrees: the made-up library's artists (keys from 100, as their pages have them), each
// sounding like ten others along a ring; the ways worked out here as the server would.
const SOUNDS = [1, 4, 6, 9, 11, 15, 19, 22]
const NAMES = [...new Set(ARTISTS)]
const M = NAMES.length
const degreesArtist = (i: number) => ({ key: 100 + i, title: NAMES[i], thumb: `/cover/${NAMES[i]}` })
const soundsLike = (i: number) => SOUNDS.map((k) => (i + k) % M)
function stepsTo(goal: number): Map<number, number> {
  const far = new Map([[goal, 0]])
  for (let d = 0; far.size < M && d < M; d++)
    for (let i = 0; i < M; i++) if (!far.has(i) && soundsLike(i).some((j) => far.get(j) === d)) far.set(i, d + 1)
  return far
}
let degrees = { round: 0, start: 0, goal: 0, path: [0], undos: 0, score: 0, far: new Map<number, number>() }
// The level: how many choices a step shows, backsies a round, and points for the shortest way.
const DEGREES_RULES = { easy: [3, 3, 200], medium: [4, 2, 300], hard: [6, 1, 400] } as const
let degreesLevel: keyof typeof DEGREES_RULES = 'medium'
/** A step's few choices: one nearer the goal, then the rest, in a mixed order. */
function degreesChoices(at: number): number[] {
  const all = soundsLike(at)
  const here = degrees.far.get(at) ?? 99
  const nearer = all.find((j) => degrees.far.get(j) === here - 1)
  const picked = [...(nearer === undefined ? [] : [nearer]), ...all.filter((j) => j !== nearer)].slice(0, DEGREES_RULES[degreesLevel][0])
  return picked.sort((a, b) => ((a * 7) % M) - ((b * 7) % M))
}
let degreesPlayers: string[] | null = null
let degreesPoints: number[] = []
const degreesTurnScores = () => degreesPlayers && turnScores(degreesPlayers, degreesPoints)
const degreesScores = [
  { user_id: 1, username: 'demo', thumb_url: null, you: true, points: 3615, games: 2, reached: 9, rounds: 10, best_score: 1980 },
  { user_id: 2, username: 'maria', thumb_url: null, you: false, points: 1740, games: 1, reached: 4, rounds: 5, best_score: 1740 },
].map((r, i) => ({ ...r, last_score: r.best_score, last_played_at: new Date(Date.now() - (i + 1) * 2 * DAY).toISOString() }))

function degreesRound() {
  const at = degrees.path[degrees.path.length - 1]
  return {
    number: degrees.round,
    start: degreesArtist(degrees.start),
    goal: degreesArtist(degrees.goal),
    path: degrees.path.map(degreesArtist),
    choices: degreesChoices(at).map(degreesArtist),
    clicks: degrees.path.length - 1,
    undos: degrees.undos,
  }
}

/** The artist furthest from `start` (the most clicks away). */
function furthest(start: number): number {
  let best = (start + 1) % M
  for (let g = 0; g < M; g++) if (g !== start && (stepsTo(g).get(start) ?? 0) > (stepsTo(best).get(start) ?? 0)) best = g
  return best
}

function degreesGame({ players, each, level }: Partial<Turns> & { level?: keyof typeof DEGREES_RULES }) {
  degreesLevel = level ?? 'medium'
  const goal = furthest(0)
  degrees = { round: 0, start: 0, goal, path: [0], undos: 0, score: 0, far: stepsTo(goal) }
  degreesPlayers = players ?? null
  degreesPoints = []
  const rounds = players && each ? players.length * each : 5
  const backsies = DEGREES_RULES[degreesLevel][1]
  return {
    id: 1,
    level: degreesLevel,
    rounds,
    seconds: 30,
    backsies,
    free_undos: backsies,
    undo_cost: 0,
    most_clicks: 12,
    round: degreesRound(),
    players: degreesPlayers,
  }
}

function degreesMove(artist: number | null) {
  const before = degrees.path[degrees.path.length - 1]
  if (artist === null) return { round: degreesRound(), direction: null, score: degrees.score, finished: false, scores: degreesTurnScores() }
  const i = artist - 100
  degrees.path = [...degrees.path, i]
  if (i === degrees.goal) return degreesEnd('reached')
  const was = degrees.far.get(before) ?? 99
  const now = degrees.far.get(i) ?? 99
  const direction = now < was ? 'closer' : now === was ? 'same' : 'further'
  return { round: degreesRound(), direction, score: degrees.score, finished: false, scores: degreesTurnScores() }
}

function degreesUndo() {
  degrees.path = degrees.path.slice(0, -1)
  degrees.undos += 1
  return { round: degreesRound(), direction: null, score: degrees.score, finished: false, scores: degreesTurnScores() }
}

function degreesEnd(outcome: 'reached' | 'gave_up') {
  const clicks = degrees.path.length - 1
  const shortest = degrees.far.get(degrees.start) ?? 0
  const way = [degrees.start]
  while (way[way.length - 1] !== degrees.goal) {
    const at = way[way.length - 1]
    way.push(soundsLike(at).find((j) => degrees.far.get(j) === (degrees.far.get(at) ?? 0) - 1)!)
  }
  const top = DEGREES_RULES[degreesLevel][2]
  const more = Math.max(0, clicks - shortest)
  const points =
    outcome === 'reached'
      ? { clicks: Math.round(top * Math.max(0.2, 1 - 0.2 * more)), shortest: 0, speed: Math.round(top * 0.25 * 0.82), undos: 0, total: 0 }
      : null
  if (points) points.total = points.clicks + points.speed
  degrees.score += points?.total ?? 0
  degreesPoints[degrees.round] = points?.total ?? 0
  const rating = more === 0 ? 'amazing' : more === 1 ? 'great' : more <= 3 ? 'decent' : 'there'
  const end = { outcome, clicks, shortest, way: way.map(degreesArtist), rating: outcome === 'reached' ? rating : null, points }
  const done = degreesRound()
  const next = (degrees.start + 7) % M
  degrees = { ...degrees, round: degrees.round + 1, start: next, path: [next], undos: 0, goal: furthest(next) }
  degrees.far = stepsTo(degrees.goal)
  return {
    round: { ...done, choices: [] },
    direction: outcome === 'reached' ? 'closer' : null,
    end,
    next: degreesRound(),
    score: degrees.score,
    finished: false,
    scores: degreesTurnScores(),
  }
}

// The quiz: album years and covers (the made-up library's), each right answer kept here; an
// adaptive game's questions handed out one at a time.
type QuizLevel = 'easy' | 'medium' | 'hard' | 'adaptive'
let quizAnswers: number[] = []
let quizScore = 0
let quizLater: unknown[] = []
let quizSkill: number | null = null
// Taking turns: the players, and each answer's points (question i is player i % n's).
let quizPlayers: string[] | null = null
let quizPoints: number[] = []
const turnScores = (players: string[], points: number[]) =>
  players.map((_, p) => points.reduce((sum, x, i) => (i % players.length === p ? sum + x : sum), 0))
const parties = [
  {
    game: 'quiz',
    id: 7,
    level: 'medium',
    players: ['Sam', 'Alex', 'Jo'],
    scores: [1380, 1610, 940],
    finished_at: new Date(Date.now() - 2 * DAY).toISOString(),
  },
  {
    game: 'six_degrees',
    id: 4,
    level: null,
    players: ['Sam', 'Alex'],
    scores: [1120, 1120],
    finished_at: new Date(Date.now() - 5 * DAY).toISOString(),
  },
]
const quizScores = [
  { user_id: 2, username: 'maria', thumb_url: null, you: false, points: 4210, games: 3, correct: 24, questions: 30, best_score: 1690 },
  { user_id: 1, username: 'demo', thumb_url: null, you: true, points: 2980, games: 2, correct: 16, questions: 20, best_score: 1550 },
].map((r, i) => ({ ...r, last_score: r.best_score - 200, last_played_at: new Date(Date.now() - (i + 1) * 3 * DAY).toISOString() }))

function quizGame({ level, players, each }: { level: QuizLevel } & Partial<Turns>) {
  const step = { easy: 6, medium: 3, hard: 1, adaptive: 3 }[level]
  const artists = [...new Set(MUSIC.map((a) => a.artist))]
  quizAnswers = []
  quizScore = 0
  quizPlayers = players ?? null
  quizPoints = []
  const count = players && each ? players.length * each : 10
  const questions = Array.from({ length: count }, (_, i) => MUSIC[i % MUSIC.length]).map((a, i) => {
    const place = (i * 7) % 4
    quizAnswers.push(place)
    if (i % 2 === 1) {
      const others = artists.filter((name) => name !== a.artist).slice(i % 3, (i % 3) + 3)
      others.splice(place, 0, a.artist)
      return {
        kind: 'cover',
        prompt: 'Whose album is this?',
        quote: null,
        picture: `/cover/${a.title}`,
        choices: others.map((label) => ({ label })),
      }
    }
    return {
      kind: 'album_year',
      prompt: `When did ${a.title} by ${a.artist} come out?`,
      quote: null,
      picture: `/cover/${a.title}`,
      choices: [0, 1, 2, 3].map((n) => ({ label: String(a.year + (n - place) * step) })),
    }
  })
  quizSkill = level === 'adaptive' && !players ? 0.4 : null
  quizLater = level === 'adaptive' ? questions.slice(1) : []
  return {
    id: 1,
    level,
    seconds: 20,
    count: questions.length,
    skill: quizSkill,
    players: quizPlayers,
    questions: level === 'adaptive' ? questions.slice(0, 1) : questions,
  }
}

function quizAnswer(body: { question: number; choice: number | null; ms: number }) {
  const answer = quizAnswers[body.question] ?? 0
  const correct = body.choice === answer
  const points = correct ? 100 + Math.round(100 * Math.max(0, 1 - body.ms / 20_000)) : 0
  quizScore += points
  quizPoints[body.question] = points
  const finished = body.question === quizAnswers.length - 1
  if (quizSkill !== null) quizSkill = Math.min(1, Math.max(0, quizSkill + (correct ? 0.05 : -0.2)))
  const scores = quizPlayers && turnScores(quizPlayers, quizPoints)
  return { correct, answer, points, score: quizScore, finished, next: quizLater.shift() ?? null, skill: quizSkill, scores }
}
