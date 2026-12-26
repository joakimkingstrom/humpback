import type { Schemas } from '../api/client'
import type { LibraryArtist } from '../api/myLibrary'
import type { GenreKey } from './genres'

/** What's in someone's library is a rule (humpback.my_library.Rule). These change it; what it
 * comes to is the server's to say (useRulePreview). Every function gives a new rule. */

type ByHand = Required<Schemas['ByHand']>
type Chosen = ByHand & { genres: GenreKey[]; artists: { key: number; genre: GenreKey | null }[] }
export type Rule = { way: Schemas['Rule']['way']; degrees: number; everything: ByHand; chosen: Chosen }
export type Place = Schemas['MyLibraryPlaceOut']
/** An artist added, left out, left out with those who sound a lot like them, or neither. */
export type Choice = Schemas['MyLibraryChoiceIn']['choice']

const byHand = (hand?: Schemas['ByHand']): ByHand => ({
  added: hand?.added ?? [],
  left_out: hand?.left_out ?? [],
  left_out_alike: hand?.left_out_alike ?? [],
})

/** The server's rule with nothing missing. */
export const ruleOf = (r?: Partial<Schemas['Rule']>): Rule => ({
  way: r?.way ?? 'chosen',
  degrees: r?.degrees ?? 0,
  everything: byHand(r?.everything),
  chosen: {
    ...byHand(r?.chosen),
    genres: r?.chosen?.genres ?? [],
    artists: (r?.chosen?.artists ?? []).map((a) => ({ key: a.key, genre: a.genre ?? null })),
  },
})

/** What's added and left out by hand, in the way it's in now. */
export const handOf = (rule: Rule): ByHand => (rule.way === 'everything' ? rule.everything : rule.chosen)

/** Whether the wizard's choices are in it (genres, or artists to go from). */
export const isBuilt = (rule: Rule) => rule.chosen.genres.length > 0 || rule.chosen.artists.length > 0

/** Artists added or left out by hand, as the server does it for one (humpback.my_library.choose). */
export function choose(rule: Rule, keys: number[], choice: Choice): Rule {
  const these = new Set(keys)
  const without = (list: number[]) => list.filter((k) => !these.has(k))
  const hand = handOf(rule)
  const next: ByHand = { added: without(hand.added), left_out: without(hand.left_out), left_out_alike: without(hand.left_out_alike) }
  if (choice !== 'none') next[choice] = [...next[choice], ...keys]
  if (rule.way === 'everything') return { ...rule, everything: next }
  const out = choice === 'left_out' || choice === 'left_out_alike'
  const artists = out ? rule.chosen.artists.filter((a) => !these.has(a.key)) : rule.chosen.artists
  return { ...rule, chosen: { ...rule.chosen, ...next, artists } }
}

/** Artists switched on. With everything in, one who was only left out by name just comes
 * back; anyone else is added by hand, which always wins. */
export function letIn(rule: Rule, keys: number[]): Rule {
  if (rule.way === 'chosen') return choose(rule, keys, 'added')
  const back = choose(rule, keys, 'none')
  return back.everything.left_out_alike.length > 0 ? choose(rule, keys, 'added') : back
}

/** A genre picked in the wizard, or not any more: the artists chosen in it go with it. */
export function setGenre(rule: Rule, genre: GenreKey, on: boolean): Rule {
  const genres = rule.chosen.genres.filter((g) => g !== genre)
  if (on) genres.push(genre)
  const artists = on ? rule.chosen.artists : rule.chosen.artists.filter((a) => a.genre !== genre)
  return { ...rule, chosen: { ...rule.chosen, genres, artists } }
}

/** What the wizard's Artists step says about an artist. */
export type Pick = 'yes' | 'left_out' | 'left_out_alike' | null

export function pickOf(rule: Rule, key: number): Pick {
  const c = rule.chosen
  if (c.artists.some((a) => a.key === key)) return 'yes'
  if (c.left_out.includes(key)) return 'left_out'
  return c.left_out_alike.includes(key) ? 'left_out_alike' : null
}

/** An artist picked or crossed out in the wizard. `genre`: the one they're picked under, which
 * is then what's around its picked artists. */
export function pick(rule: Rule, key: number, as: Pick, genre: GenreKey | null): Rule {
  const clean = choose({ ...rule, way: 'chosen' }, [key], as === 'left_out' || as === 'left_out_alike' ? as : 'none')
  const artists = clean.chosen.artists.filter((a) => a.key !== key)
  if (as === 'yes') artists.push({ key, genre })
  return { ...clean, chosen: { ...clean.chosen, artists } }
}

/** Whether the rule puts an artist in the library. */
export const isIn = (rule: Rule, place: Place | undefined) => place?.degree != null && place.degree <= rule.degrees

const NUMBERS = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six']
/** How far it strays, in words. */
export const degreesText = (n: number, none = 'Only what you chose') => (n === 0 ? none : `${NUMBERS[n]} degree${n > 1 ? 's' : ''} away`)

/** The best known of each style in turn, so no one style fills the page. (The artists come best
 * known first.) */
export function varied(artists: LibraryArtist[], n: number): LibraryArtist[] {
  const styles = new Map<string, LibraryArtist[]>()
  for (const a of artists) styles.set(a.style ?? '', [...(styles.get(a.style ?? '') ?? []), a])
  const out: LibraryArtist[] = []
  for (let turn = 0; out.length < Math.min(n, artists.length); turn++) {
    for (const list of styles.values()) if (list[turn] && out.length < n) out.push(list[turn])
  }
  return out
}
