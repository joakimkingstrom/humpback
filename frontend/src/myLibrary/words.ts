import type { LibraryArtist } from '../api/myLibrary'
import { genreName } from './genres'
import { degreesText, isIn, type Place, type Rule } from './rule'

/** What My library says about its artists. */

const others = (n: number) => `${n} who sound${n === 1 ? 's' : ''} a lot like them`
/** What each way of leaving an artist out is called, and what's said once it's done. */
export const onlyThem = (a: LibraryArtist) => `Leave out ${a.name} only`
export const andAlike = (a: LibraryArtist) =>
  a.alike ? `Leave out ${a.name} and ${others(a.alike)}` : `Leave out ${a.name}. Nobody else here sounds a lot like them`
export const leftOutText = (a: LibraryArtist, wide: boolean) => `Left out ${a.name}${wide && a.alike ? ` and ${others(a.alike)}` : ''}`

/** Why an artist is in or out, when there's more to say than their style. */
export function whyText(rule: Rule, artist: LibraryArtist, place: Place | undefined, nameOf: (key: number) => string | undefined) {
  if (!place) return null
  if (place.why === 'left_out') return 'Left out by you'
  if (place.why === 'alike')
    return `Sounds a lot like ${place.like != null ? (nameOf(place.like) ?? 'someone left out') : 'someone left out'}`
  if (place.why === 'added') return 'Added by you'
  if (place.why === 'chosen') return 'Chosen by you'
  if (!isIn(rule, place)) return null
  if (place.why === 'near' && place.degree) return degreesText(place.degree)
  if (place.why === 'genre') {
    const genre = artist.genres.find((g) => rule.chosen.genres.includes(g))
    return genre ? `All of ${genreName(genre)}` : null
  }
  return null
}
