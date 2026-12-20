import { type Schemas } from '../../api/client'
import { type TagKind } from '../../api/library'
import { isVariousArtists } from '../../format'
import { type CoverSize } from '../../coverSize'

export const nothing = () => {}
export const FILTER_KINDS: [TagKind, string][] = [
  ['genre', 'Genres'],
  ['style', 'Styles'],
  ['mood', 'Moods'],
]
export const TAG_KIND_KEYS = FILTER_KINDS.map(([k]) => k)

/** The library's artists, by cover size. */
export const ARTIST_GRIDS: Record<CoverSize, string> = {
  small: 'grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8',
  medium: 'grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6',
  large: 'grid grid-cols-1 gap-5 min-[420px]:grid-cols-2 md:grid-cols-3 lg:grid-cols-4',
}
/** An artist's albums (in the wider column), by cover size. */
export const ALBUM_GRIDS: Record<CoverSize, string> = {
  small: 'grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-5',
  medium: 'grid grid-cols-2 gap-4 sm:grid-cols-3',
  large: 'grid grid-cols-1 gap-5 min-[420px]:grid-cols-2',
}

const RELEASE_ORDER = ['Album', 'EP', 'Single', 'Live', 'Compilation', 'Soundtrack']
export const RELEASE_HEADINGS: Record<string, string> = {
  Album: 'Albums',
  EP: 'EPs',
  Single: 'Singles',
  Live: 'Live',
  Compilation: 'Compilations',
  Soundtrack: 'Soundtracks',
}

/** An artist's releases grouped by type (albums, EPs, singles, live, compilations…), each
 * group in the order given (oldest first), as the artist page shows them. */
export function releaseGroups(albums: Schemas['AlbumSummary'][]): [string, Schemas['AlbumSummary'][]][] {
  const groups = new Map<string, Schemas['AlbumSummary'][]>()
  for (const al of albums) groups.set(al.release_type ?? 'Album', [...(groups.get(al.release_type ?? 'Album') ?? []), al])
  const rank = (type: string) => {
    const i = RELEASE_ORDER.indexOf(type)
    return i < 0 ? RELEASE_ORDER.length : i
  }
  return [...groups.entries()].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b))
}

export type HeroArtist = {
  item_key: number
  title: string
  art: string | null
  fanart?: Schemas['ArtistFanartOut'] | null
  albums?: { thumb: string | null }[]
}

/** The covers a header can be made of: "Various Artists" has no face, so their releases
 * stand in (unless the owner chose a picture for them). None: no collage. */
export function heroCovers(a: HeroArtist): string[] {
  if (!isVariousArtists(a.title) || (a.fanart?.background && a.fanart.background_chosen)) return []
  return [...new Set((a.albums ?? []).map((al) => al.thumb).filter((t): t is string => Boolean(t)))]
}

const COLLAGE_TILES = 96 // enough for four rows on the widest window

/** The covers in an order of their own for each `seed`, gone through again until there are
 * enough to fill the header. */
export function collageOf(covers: string[], seed: number): string[] {
  let state = seed >>> 0
  const random = () => {
    // (mulberry32: the same order every time for the same seed.)
    state = (state + 0x6d2b79f5) >>> 0
    let t = state
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
  const out: string[] = []
  while (covers.length > 0 && out.length < COLLAGE_TILES) {
    const round = [...covers]
    for (let i = round.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1))
      ;[round[i], round[j]] = [round[j], round[i]]
    }
    out.push(...round)
  }
  return out.slice(0, COLLAGE_TILES)
}

/** Where Play's artist header's picture comes from, decided before anything's drawn (so the
 * header doesn't come and go): Plex's (the server owner's choice) when it has one, else
 * fanart.tv's background; none, no header. */
export function heroPicture(a: HeroArtist): 'fanart' | 'plex' | 'collage' | null {
  if (a.fanart?.background && a.fanart.background_chosen) return 'fanart' // (the owner chose it: before the library's own)
  if (heroCovers(a).length > 0) return 'collage'
  return a.art ? 'plex' : a.fanart?.background ? 'fanart' : null
}
