/**
 * My library in the screenshots: a few hundred made-up artists on the soniverse, and the
 * server's answers about a rule (a small copy of humpback.my_library.work_out).
 */
import { ALBUMS, ARTISTS } from './music'
import type { GenreKey } from '../../src/myLibrary/genres'
import { choose, ruleOf, type Choice, type Place, type Rule } from '../../src/myLibrary/rule'

type Route = [RegExp, string, (body: unknown, url: URL) => unknown]
type Made = { key: number; name: string; genre: GenreKey; style: string; tracks: number; x: number; y: number; popularity: number }

// Each genre: where it is on the map, how many artists it has, and its styles.
const PLACES: [GenreKey, number, number, number, string[]][] = [
  ['rock', -0.1, 0.05, 110, ['Indie Rock', 'Alternative Rock', 'Post-Punk', 'Classic Rock', 'Shoegaze', 'Punk']],
  ['metal', -0.62, -0.38, 46, ['Black Metal', 'Doom Metal', 'Heavy Metal', 'Sludge Metal']],
  ['pop', 0.3, 0.3, 28, ['Synth-pop', 'Dream Pop', 'Chamber Pop']],
  ['electronic', 0.64, -0.08, 52, ['Ambient', 'House', 'Techno', 'Downtempo']],
  ['hiphop', 0.52, -0.55, 24, ['Boom Bap', 'Trip Hop', 'Jazzy Hip-Hop']],
  ['funk', 0.1, -0.6, 34, ['Soul', 'Funk', 'Neo Soul', 'Disco']],
  ['jazz', -0.18, -0.78, 20, ['Hard Bop', 'Fusion', 'Cool Jazz']],
  ['classical', 0.75, 0.62, 12, ['Modern Classical', 'Baroque']],
  ['folk', -0.45, 0.6, 32, ['Folk', 'Country', 'Americana']],
  ['blues', -0.38, -0.5, 14, ['Delta Blues', 'Chicago Blues']],
  ['reggae', 0.2, -0.88, 12, ['Dub', 'Roots Reggae']],
  ['soundtracks', 0.5, 0.75, 10, ['Score', 'Theme']],
]
const FIRST =
  'Velvet Paper Copper Midnight Glass Hollow Silver Wooden Electric Northern Quiet Crooked Golden Distant Little Burning Marble Lonesome Plastic Winter Tidal Lunar Rusty Gentle Broken Emerald Restless Salted Woollen Amber'.split(
    ' ',
  )
const LAST =
  'Lanterns Kettles Harbour Foxes Parade Orchard Engines Umbrellas Pilots Teapots Meadow Tigers Letters Radio Cousins Comets Biscuits Gardeners Signals Otters Ladders Weather Pigeons Theatre Sailors Buttons Mountains Clockwork Postmen Thunder'.split(
    ' ',
  )

let seed = 7
const random = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646
const about = (spread: number) => (random() + random() + random() - 1.5) * spread

const made: Made[] = []
for (const [genre, x, y, count, styles] of PLACES) {
  for (let i = 0; i < count; i++) {
    const n = made.length
    const style = styles[Math.floor(random() * styles.length)]
    const turn = (styles.indexOf(style) / styles.length) * Math.PI * 2
    made.push({
      key: 20_000 + n,
      name: `${FIRST[n % FIRST.length]} ${LAST[(n * 7 + Math.floor(n / FIRST.length)) % LAST.length]}`,
      genre,
      style,
      tracks: 4 + Math.floor(random() ** 2 * 160),
      x: x + Math.cos(turn) * 0.14 + about(0.3),
      y: y + Math.sin(turn) * 0.14 + about(0.3),
      popularity: Math.floor(random() * 100),
    })
  }
}
// The bands everywhere else in the screenshots are rock's best known.
ARTISTS.forEach((name, i) => Object.assign(made[i], { key: 100 + i, name, popularity: 100 - i / 10, tracks: 40 + i }))
made.sort((a, b) => b.popularity - a.popularity)

const byKey = new Map(made.map((a) => [a.key, a]))
const near = new Map(
  made.map((a) => [
    a.key,
    made
      .filter((b) => b !== a)
      .map((b) => ({ key: b.key, far: (a.x - b.x) ** 2 + (a.y - b.y) ** 2 }))
      .sort((b, c) => b.far - c.far)
      .slice(0, 20)
      .map((b) => b.key),
  ]),
)
const alike = (key: number) =>
  near
    .get(key)!
    .slice(0, 10)
    .filter((o) => near.get(o)!.slice(0, 10).includes(key))

function places(rule: Rule): Place[] {
  const hand = rule.way === 'everything' ? rule.everything : rule.chosen
  const out = new Map<number, Place>()
  const seeds = rule.way === 'chosen' ? rule.chosen.artists.map((a) => a.key) : []
  for (const gone of hand.left_out_alike)
    for (const key of alike(gone)) if (!seeds.includes(key)) out.set(key, { key, degree: null, why: 'alike', like: gone })
  for (const key of [...hand.left_out, ...hand.left_out_alike]) out.set(key, { key, degree: null, why: 'left_out', like: null })
  if (rule.way === 'chosen') {
    const narrowed = rule.chosen.artists.map((a) => a.genre)
    const whole = rule.chosen.genres.filter((g) => !narrowed.includes(g))
    for (const key of seeds) out.set(key, { key, degree: 0, why: 'chosen', like: null })
    for (const a of made)
      if (!out.has(a.key) && whole.includes(a.genre)) out.set(a.key, { key: a.key, degree: 0, why: 'genre', like: null })
    let edge = [...out.values()].filter((p) => p.degree === 0).map((p) => p.key)
    for (let degree = 1; degree <= 6; degree++) {
      const reached: number[] = []
      for (const from of edge)
        for (const key of near.get(from)!.slice(0, 8)) {
          if (out.has(key)) continue
          out.set(key, { key, degree, why: 'near', like: null })
          reached.push(key)
        }
      edge = reached
    }
  }
  for (const key of hand.added) out.set(key, { key, degree: 0, why: 'added', like: null })
  const everything = rule.way === 'everything'
  return made.map(
    (a) => out.get(a.key) ?? { key: a.key, degree: everything ? 0 : null, why: everything ? 'everything' : 'far', like: null },
  )
}

const within = (all: Place[], degrees: number) => all.filter((p) => p.degree != null && p.degree <= degrees)
const count = (all: Place[], degrees: number) => {
  const those = within(all, degrees)
  return { artists: those.length, tracks: those.reduce((n, p) => n + byKey.get(p.key)!.tracks, 0) }
}

let mine = { made: false, on: false, rule: ruleOf(), radio_degrees: null as number | null }
/** Whether an artist's in it, while it's what's shown. */
export const inMyLibrary = (key: number) => (mine.on ? within(places(mine.rule), mine.rule.degrees).some((p) => p.key === key) : null)
export const myLibrarySeen = () => ({ my_library_made: mine.made, my_library_on: mine.on })
const answer = () => ({ ...mine, ...(mine.made ? count(places(mine.rule), mine.rule.degrees) : { artists: 0, tracks: 0 }) })
const thumb = (a: Made) => (a.key < 1000 ? `/cover/${a.name}?round` : null)

export const myLibraryRoutes: Route[] = [
  [/^\/api\/libraries\/1\/my-library$/, 'GET', answer],
  [
    /^\/api\/libraries\/1\/my-library$/,
    'PUT',
    (b) => {
      const body = b as { rule: Rule; radio_degrees: number | null; on: boolean | null }
      mine = { made: true, on: body.on ?? (mine.made ? mine.on : true), rule: ruleOf(body.rule), radio_degrees: body.radio_degrees ?? null }
      return answer()
    },
  ],
  [
    /^\/api\/libraries\/1\/my-library$/,
    'DELETE',
    () => {
      mine = { made: false, on: false, rule: ruleOf(), radio_degrees: null }
      return answer()
    },
  ],
  [
    /^\/api\/libraries\/1\/my-library\/on$/,
    'PUT',
    (b) => {
      mine = { ...mine, on: (b as { on: boolean }).on }
      return answer()
    },
  ],
  [
    /^\/api\/libraries\/1\/my-library\/radios$/,
    'PUT',
    (b) => {
      mine = { ...mine, radio_degrees: (b as { radio_degrees: number | null }).radio_degrees }
      return answer()
    },
  ],
  [
    /^\/api\/libraries\/1\/my-library\/artists$/,
    'GET',
    () =>
      made.map((a) => ({
        key: a.key,
        name: a.name,
        thumb: thumb(a),
        tracks: a.tracks,
        genres: [a.genre],
        style: a.style,
        popularity: Math.round(a.popularity),
        alike: alike(a.key).length,
      })),
  ],
  [
    /^\/api\/libraries\/1\/my-library\/artists\/\d+$/,
    'PUT',
    (b, url) => {
      mine = { ...mine, rule: choose(mine.rule, [Number(url.pathname.split('/').pop())], (b as { choice: Choice }).choice) }
      return answer()
    },
  ],
  [
    /^\/api\/libraries\/1\/library\/search$/,
    'GET',
    (_, url) => {
      const q = (url.searchParams.get('q') ?? '').toLowerCase()
      const whole = !mine.on || url.searchParams.get('whole') === 'true'
      const hits = made.filter((a) => a.name.toLowerCase().includes(q) && (whole || inMyLibrary(a.key))).slice(0, 6)
      return {
        artists: hits.map((a) => ({
          item_key: a.key,
          title: a.name,
          subtitle: null,
          thumb: thumb(a),
          artist_item_key: a.key,
          in_my_library: inMyLibrary(a.key),
        })),
        albums: [],
        songs: [],
      }
    },
  ],
  [
    /^\/api\/libraries\/1\/my-library\/preview$/,
    'POST',
    (b) => {
      const all = places(ruleOf(b as Rule))
      return { artists: all, degrees: [0, 1, 2, 3, 4, 5, 6].map((degree) => ({ degree, ...count(all, degree) })) }
    },
  ],
  [
    /^\/api\/libraries\/1\/my-library\/examples$/,
    'POST',
    (b) => {
      const { rule, avoid } = b as { rule: Rule; avoid: number[] }
      const from = within(places(ruleOf(rule)), rule.degrees).map((p) => byKey.get(p.key)!)
      return Array.from({ length: Math.min(8, from.length) }, (_, i) => {
        const a = from[(i * 13 + avoid.length * 5) % from.length]
        const album = ALBUMS[(i + avoid.length) % ALBUMS.length]
        return {
          item_key: 5000 + ((i * 17 + avoid.length) % 400),
          title: album.tracks[i % album.tracks.length],
          artist_key: a.key,
          artist: a.name,
          album: album.title,
          thumb: `/cover/${album.title}`,
          style: a.style,
          duration_ms: 214_000,
          start_ms: 61_000,
        }
      })
    },
  ],
  [
    /^\/api\/libraries\/1\/soniverse$/,
    'GET',
    () => ({
      state: 'ready',
      artists: made.map((a) => ({
        key: a.key,
        name: a.name,
        tracks: a.tracks,
        genre: a.genre,
        style: a.style,
        p2: [a.x, a.y],
        p3: [a.x, a.y, 0],
        crowd2: 0.5,
        crowd3: 0.5,
        near: near.get(a.key)!.slice(0, 8),
      })),
      missing: 0,
      made_at: '2026-12-20T03:00:00Z',
    }),
  ],
]
