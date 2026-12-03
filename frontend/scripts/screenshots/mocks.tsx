/**
 * The app with its API mocked, for screenshots (the website's and the README's): made-up
 * artists, albums and tracks with cartoon covers (music.ts), so no one's real library or
 * artwork is shown.
 * Loaded by index.html; shoot.mjs drives it. Nothing here is part of the app.
 */
import { ALBUMS as MUSIC, ARTISTS, LYRICS, drawnCover } from './music'

const PAL = [['#e8794a', '#5b1d3c'], ['#3d7fd6', '#141c3a'], ['#2e9e7b', '#0f2a26'], ['#d9a441', '#3b2208'], ['#a35bd6', '#24113a'], ['#d6455b', '#2a0d16'], ['#5bc0d6', '#0d2a33'], ['#c2c25b', '#2a2a0d']]
const hash = (s: string) => [...s].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7)
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;')
const stationCover = (name: string, colours?: string[]) => {
  const [a, b] = colours ? [colours[0], colours[2] ?? colours[1]] : PAL[hash(name) % PAL.length]
  return 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="600" height="600" fill="url(#g)"/><text x="44" y="150" font-family="Impact, Haettenschweiler, sans-serif" font-size="84" fill="white">${esc(name.toUpperCase().split(', ')[0])}</text>${name.includes(', ') ? `<text x="44" y="245" font-family="Impact, sans-serif" font-size="84" fill="white">${esc(name.toUpperCase().split(', ')[1])}</text>` : ''}</svg>`)
}
// Plex's mixes, each with the bands it draws on (by their place in MUSIC): its cover is a
// mosaic of four of their albums, as Plex draws a mix's.
const MIXES: [string, number[]][] = [['Satin Tube Mix', [0, 15, 22, 25]], ['Classic Rock Mix', [2, 5, 11, 17]], ['Late Night Mix', [9, 13, 6, 7]], ['Britpop Mix', [19, 20, 12, 14]], ['Discovery Mix', [1, 8, 23, 24]]]
const mosaic = (name: string, albums: number[]) =>
  'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><defs><linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset=".45" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".9"/></linearGradient></defs>${albums.map((a, k) => `<image href="${MUSIC[a].art}" x="${(k % 2) * 300}" y="${Math.floor(k / 2) * 300}" width="300" height="300"/>`).join('')}<rect width="600" height="600" fill="url(#shade)"/><text x="40" y="548" font-family="'Avenir Next', Futura, 'Helvetica Neue', sans-serif" font-size="50" font-weight="700" letter-spacing="-1" fill="white">${esc(name)}</text></svg>`)
const cover = (name: string, round = false) => {
  const drawn = drawnCover(name)
  if (drawn) return drawn
  const mix = MIXES.find(([title]) => title === name)
  if (mix) return mosaic(...mix)
  const [a, b] = PAL[hash(name) % PAL.length]
  const k = hash(name + 'x')
  const shape = k % 3 === 0 ? `<circle cx="300" cy="260" r="${120 + (k % 60)}" fill="none" stroke="white" stroke-opacity=".55" stroke-width="10"/>` : k % 3 === 1 ? `<rect x="150" y="120" width="300" height="300" transform="rotate(${k % 40} 300 270)" fill="white" fill-opacity=".14"/>` : `<path d="M0 ${380 + (k % 80)} Q 300 ${200 + (k % 100)} 600 ${360 + (k % 60)} L600 600 L0 600Z" fill="white" fill-opacity=".16"/>`
  const text = round ? '' : `<text x="40" y="548" font-family="'Avenir Next', Futura, 'Helvetica Neue', sans-serif" font-size="50" font-weight="700" letter-spacing="-1" fill="white">${esc(name.slice(0, 22))}</text>`
  return 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="600" height="600" fill="url(#g)"/>${shape}${text}</svg>`)
}
const N = MUSIC.length
const artItem = (i: number) => ({ rating_key: 100 + i, title: ARTISTS[i], thumb: `/cover/${ARTISTS[i]}?round` })
const albumItem = (i: number) => ({ rating_key: 200 + i, title: MUSIC[i].title, year: MUSIC[i].year, thumb: `/cover/${MUSIC[i].title}`, popularity: null, critic_rating: null, track_count: 10, user_rating: i % 3 ? null : 8, plays: 12 - (i % 9), play_rank: 0.5, release_type: 'Album', video: null, lyrics: null, artist_rating_key: 100 + i, artist_title: ARTISTS[i], added_at: '2026-01-01T00:00:00Z' })
// Track k of album a is row a + k·N (so the rows go round the albums, one track of each at a time).
const row = (i: number) => { const al = i % N; const { title: album, year, tracks, genre } = MUSIC[al]; const ar = al; return { rating_key: 5000 + i, title: tracks[Math.floor(i / N) % tracks.length], artist: ARTISTS[ar], artist_rating_key: 100 + ar, album_title: album, album_rating_key: 200 + al, album_thumb: `/cover/${album}`, year, disc: 1, number: (i % 10) + 1, duration_ms: 180000 + (i * 7919) % 160000, plays: (i * 31) % 17, last_played: i % 3 ? new Date(Date.now() - i * 3600e3).toISOString() : null, user_rating: i % 4 === 0 ? 8 : i % 7 === 0 ? 10 : null, added_at: new Date(Date.now() - i * 86400e3).toISOString(), popularity: (i * 7717) % 900000, genres: [genre], format: i % 5 ? 'flac' : 'mp3', size: 20e6 + (i * 1234567) % 30e6, lyrics: ['synced', 'plain', 'none', 'word', null][i % 5] } }
const item = (i: number) => { const r = row(i); return { item_id: 1000 + i, rating_key: r.rating_key, title: r.title, artist: r.artist, album: r.album_title, album_rating_key: r.album_rating_key, artist_rating_key: r.artist_rating_key, duration_ms: r.duration_ms, thumb: r.album_thumb, codec: 'flac', container: 'flac', bitrate: 1411, sampling_rate: 44100, bit_depth: 16, loudness: -9, gain: -9, peak: 1, start_ramp: [], end_ramp: [] } }
// What plays: the first album, in order.
const queue = { queue_id: 55, version: 1, selected_item_id: 1000, total: MUSIC[0].tracks.length, shuffled: false, items: MUSIC[0].tracks.map((_, k) => ({ ...item(k * N), item_id: 1000 + k })) }
let prefs: Record<string, unknown> = { play_home: ['played', 'mixes', 'radios', 'repeat', 'rediscover', 'artists'], play_pins: [{ kind: 'album', key: '200', title: MUSIC[0].title, subtitle: ARTISTS[0], thumb: `/cover/${MUSIC[0].title}` }, { kind: 'artist', key: '101', title: ARTISTS[1], thumb: `/cover/${ARTISTS[1]}?round` }], player: { tap: 'one', mini_size: 'm', cover_side: 'left', track_list: 'flip', sidebar: true }, background: { mode: 'off', family: 'blue', speed: 'normal', blur: 0 } }
const me = () => ({ id: 1, username: 'alex', email: null, thumb_url: null, is_admin: true, preferences: prefs })
const stationsMine = [{ id: 1, name: 'Your library, tuned', picture: 3, picture_preset: null, picture_colours: null, source: { kind: 'library' }, dj: 'bridge', left_out: [], dials: { energy: 0, popularity: 0, rating: 0 }, rules: { queue: 'shown', skip: true, back: true }, ready_made: 'library' }, { id: 2, name: 'Real radio', picture: 5, picture_preset: null, picture_colours: null, source: { kind: 'library' }, dj: 'bridge', left_out: [], dials: { energy: 0, popularity: 1, rating: 0 }, rules: { queue: 'next', skip: false, back: false }, ready_made: 'real' }]
const preset = (id: number, name: string, style: Record<string, unknown>, def = false) => ({ id, name, is_default: def, for_gigs: false, style: { background: 'gradient', pattern: 'stripes', colors: ['#f2ad45', '#d95926', '#3a1c4a'], font: 'Anton', text_color: '#ffffff', text_size: 'normal', text_case: 'upper', position: 'bottomleft', shadow: true, panel: false, tag: '', ...style } })
const routes: [RegExp, string, (body: unknown, url: URL) => unknown][] = [
  [/^\/api\/auth\/me$/, 'GET', () => me()],
  [/^\/api\/auth\/me\/preferences$/, 'PUT', (b) => ((prefs = { ...prefs, ...(b as object) }), me())],
  [/^\/api\/servers$/, 'GET', () => [{ id: 1, machine_identifier: 'x', name: 'Home', is_owner: true, approved: true, connection_kind: 'local', music_section_keys: ['3'], last_connected_at: null }]],
  [/^\/api\/servers\/1\/sync$/, 'GET', () => ({ active: null, last: { status: 'succeeded' }, counts: {} })],
  [/^\/api\/servers\/1\/player\/hubs$/, 'GET', () => [{ id: 'music.recent.played', title: 'Recently played', items: MUSIC.map((a, i) => ({ kind: 'album', rating_key: 200 + i, title: a.title, subtitle: a.artist, thumb: `/cover/${a.title}` })) }]],
  [/^\/api\/servers\/1\/player\/mixes$/, 'GET', () => MIXES.map(([t, bands], i) => ({ title: t, key: `/library/metadata/${300 + i}`, subtitle: `${ARTISTS[bands[0]]}, ${ARTISTS[bands[1]]} and more`, thumb: `/cover/${t}` }))],
  [/^\/api\/stats\/overview$/, 'GET', () => ({ top_albums: MUSIC.map((a, i) => ({ rating_key: 200 + i, name: a.title, artist: a.artist, thumb: `/cover/${a.title}`, listens: 30 - i })), top_artists: ARTISTS.map((n, i) => ({ rating_key: 100 + i, name: n, thumb: `/cover/${n}?round`, listens: 80 - i * 5 })), top_tracks: Array.from({ length: 12 }, (_, i) => ({ rating_key: 200 + (i % N), track_rating_key: 5000 + i, name: row(i).title, artist: row(i).artist, artist_rating_key: row(i).artist_rating_key, thumb: row(i).album_thumb, listens: 24 - i })) })],
  [/^\/api\/stats\/rediscover$/, 'GET', () => ({ forgotten: { items: Array.from({ length: 12 }, (_, i) => { const r = row(i + 20); return { rating_key: r.rating_key, title: r.title, artist: r.artist, album: r.album_title, album_rating_key: r.album_rating_key, artist_rating_key: r.artist_rating_key, thumb: r.album_thumb } }) } })],
  [/^\/api\/servers\/1\/library\/recent$/, 'GET', () => MUSIC.map((a, i) => ({ rating_key: 200 + i, title: a.title, subtitle: a.artist, thumb: `/cover/${a.title}` })).reverse()],
  [/^\/api\/servers\/1\/radio\/stations$/, 'GET', () => stationsMine],
  [/^\/api\/servers\/1\/player\/stations$/, 'GET', () => ['Library Radio', 'Deep Cuts Radio', 'Time Travel Radio'].map((title, i) => ({ title, station: `/library/sections/3/stations/${i + 1}`, thumb: null }))],
  [/^\/api\/servers\/1\/player\/sessions$/, 'GET', () => []],
  [/^\/api\/servers\/1\/playlists$/, 'GET', () => []],
  [/^\/api\/servers\/1\/player\/queues$/, 'POST', () => queue],
  [/^\/api\/servers\/1\/player\/queues\/\d+$/, 'GET', () => queue],
  [/^\/api\/servers\/1\/player\/timeline$/, 'POST', () => null],
  [/^\/api\/servers\/1\/player\/tracks\/\d+\/lyrics$/, 'GET', () => ({ kind: 'synced', lines: LYRICS.map((text, k) => ({ time_ms: k * 5000, text, words: [] })) })],
  [/^\/api\/servers\/1\/library\/albums$/, 'GET', () => ({ items: MUSIC.map((_, i) => albumItem(i)), total: N, offset: 0, types: { Album: N } })],
  [/^\/api\/servers\/1\/library\/albums\/\d+$/, 'GET', () => ({ ...albumItem(0), summary: 'Their debut, recorded in one afternoon in a borrowed kitchen: a droning viola, a very patient drummer, and one zucchini.', studio: 'Greengrocer Records', your_listens: { listens: 38, first_at: '2021-03-02T20:00:00Z', last_at: '2026-11-30T21:00:00Z', years: [{ year: 2024, listens: 12 }, { year: 2025, listens: 17 }, { year: 2026, listens: 9 }], songs: [], artist_keys: [], album_key: null }, lyrics: null, colours: null, tracks: queue.items.map((x, i) => ({ rating_key: x.rating_key, title: x.title, original_title: null, disc: 1, number: i + 1, duration_ms: x.duration_ms, popularity: 1000, user_rating: null, plays: 3, album_rating_key: 200, album_title: MUSIC[0].title, album_thumb: `/cover/${MUSIC[0].title}`, artist_rating_key: 100, listens: 3, seen_live: 0, cover_of: null, lyrics: null })), tags: [{ kind: 'genre', name: 'Art Rock' }] })],
  [/^\/api\/servers\/1\/library\/artists\/\d+$/, 'GET', () => ({ ...artItem(0), country: 'NO', summary: 'Satin Tube play slow, droning songs about errands, recorded in a converted greengrocer\'s on a quiet street.', tags: [{ kind: 'genre', name: 'Art Rock' }, { kind: 'genre', name: 'Proto-punk' }], similar: ARTISTS.slice(1, 5).map((n, i) => ({ name: n, rating_key: 101 + i })), albums: [], popularity: 420000, plays: 230, user_rating: 9, art: null })],
  [/^\/api\/servers\/1\/library\/artists\/\d+\/members$/, 'GET', () => ({ status: 'none', members: [] })],
  [/^\/api\/servers\/1\/library\/tags$/, 'GET', () => [{ id: 1, kind: 'genre', name: 'Art Rock', count: 4 }, { id: 2, kind: 'genre', name: 'Britpop', count: 3 }]],
  [/^\/api\/servers\/1\/playlist-art\/presets$/, 'GET', () => [preset(1, 'Sunset', {}, true), preset(2, 'Stripes', { background: 'pattern', colors: ['#1f3a8a', '#c2410c', '#1f3a8a'], text_case: 'none', position: 'center' }), preset(3, 'Night', { colors: ['#1e3a5f', '#0b1426', '#5bc0d6'] })]],
  [/^\/api\/servers\/1\/playlist-art\/preview$/, 'POST', (b) => { const st = (b as { style: { colors: string[] }; title: string }); return { image: stationCover(st.title || 'A station', st.style.colors), fits: true, shown: st.title, rows: 1, font_px: 100, photos: 0 } }],
  [/^\/api\/servers\/1\/mixes$/, 'GET', () => []],
  [/^\/api\/sharing$/, 'GET', () => ({ enabled: true, can_enable: true, address: 'https://music.example.org', expiry: 'never', bandwidth_mb: null })],
  [/^\/api\/shares$/, 'GET', () => []],
  [/^\/api\/live\/settings$/, 'GET', () => ({ place_name: null })],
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
Element.prototype.setAttribute = function (name: string, value: string) { if (this.tagName === 'IMG' && name === 'src') value = fix(value); return setAttr.call(this, name, value) }
const desc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src')!
Object.defineProperty(HTMLImageElement.prototype, 'src', { get() { return desc.get!.call(this) }, set(v: string) { desc.set!.call(this, fix(v)) } })
HTMLMediaElement.prototype.play = function () { this.dispatchEvent(new Event('playing')); return Promise.resolve() }
const addL = EventTarget.prototype.addEventListener
EventTarget.prototype.addEventListener = function (this: EventTarget, t: string, ...rest: never[]) { if (this instanceof HTMLMediaElement && t === 'error') return; return (addL as (...a: unknown[]) => void).call(this, t, ...rest) } as typeof addL
const realFetch = window.fetch
window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
  const req = input instanceof Request ? input : new Request(input, init)
  const url = new URL(req.url, location.href)
  if (!url.pathname.startsWith('/api/')) return realFetch(input, init)
  const body = req.method === 'GET' || req.method === 'DELETE' ? null : await req.clone().json().catch(() => null)
  if (url.pathname === '/api/servers/1/library/tracks') {
    const o = Number(url.searchParams.get('offset') ?? 0), l = Number(url.searchParams.get('limit') ?? 100), total = 4812
    return new Response(JSON.stringify({ items: Array.from({ length: Math.max(0, Math.min(l, total - o)) }, (_, k) => row(o + k)), total, offset: o, limit: l, formats: o ? [] : ['flac', 'mp3'] }), { headers: { 'Content-Type': 'application/json' } })
  }
  for (const [re, method, fn] of routes)
    if (re.test(url.pathname) && method === req.method) {
      const out = fn(body, url)
      return out === null ? new Response(null, { status: 204 }) : new Response(JSON.stringify(out), { status: 200, headers: { 'Content-Type': 'application/json' } })
    }
  return new Response(JSON.stringify({ detail: 'mocked away' }), { status: 404, headers: { 'Content-Type': 'application/json' } })
}
localStorage.setItem('plekstender-play-mode', '1')
const page = location.pathname
history.replaceState(null, '', new URLSearchParams(location.search).get('at') ?? '/play')
// (A reload, Vite's own included, comes back here, mocked.)
window.addEventListener('beforeunload', () => history.replaceState(null, '', `${page}?at=${encodeURIComponent(location.pathname + location.search)}`))
await import('../../src/main')
