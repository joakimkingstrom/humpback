import type { Schemas } from '../api/client'

/** The broad genres My library is chosen from, in the server's order (humpback.my_library),
 * each with its colour on the map, on the record, and in the lists. */

export type GenreKey = Schemas['MyLibraryArtistOut']['genres'][number]
type Genre = { key: GenreKey; name: string; hue: number }

/** (Artists that fit none of these are Other: grey, and not one to choose.) */
export const GENRES: Genre[] = [
  { key: 'rock', name: 'Rock', hue: 36 },
  { key: 'metal', name: 'Metal', hue: 8 },
  { key: 'pop', name: 'Pop', hue: 338 },
  { key: 'electronic', name: 'Electronic', hue: 222 },
  { key: 'hiphop', name: 'Hip hop', hue: 290 },
  { key: 'funk', name: 'Funk & soul', hue: 176 },
  { key: 'jazz', name: 'Jazz', hue: 50 },
  { key: 'classical', name: 'Classical', hue: 256 },
  { key: 'folk', name: 'Folk & country', hue: 100 },
  { key: 'blues', name: 'Blues', hue: 205 },
  { key: 'reggae', name: 'Reggae', hue: 132 },
  { key: 'soundtracks', name: 'Soundtracks', hue: 312 },
]
const BY_KEY = new Map(GENRES.map((g) => [g.key, g]))

export const genreName = (key: GenreKey) => BY_KEY.get(key)?.name ?? 'Other'
export const genreHue = (key: GenreKey | undefined) => (key ? BY_KEY.get(key)?.hue : undefined) ?? null

/** A genre's colour (grey for Other, and for artists not analysed yet). */
export const genreColour = (key: GenreKey | undefined, light = 62, strong = 68) => {
  const hue = genreHue(key)
  return hue === null ? `hsl(210 8% ${light}%)` : `hsl(${hue} ${strong}% ${light}%)`
}
