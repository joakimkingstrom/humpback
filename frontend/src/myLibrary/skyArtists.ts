import { useMemo } from 'react'
import { useArtistsToChoose, useMyLibrary, useRulePreview } from '../api/myLibrary'
import { useSoniverse } from '../api/soniverse'
import { handOf, isIn, ruleOf, type Place, type Rule } from './rule'
import type { SkyArtist, SkyShown } from './sky'

/** The server's artists on the soniverse, with their genres here. Null until it's known;
 * empty when the sonic analysis hasn't got that far. */
export function useSkyArtists(libraryId: number): SkyArtist[] | null {
  const map = useSoniverse(libraryId, true)
  const list = useArtistsToChoose(libraryId)
  return useMemo(() => {
    if (map.isError) return []
    if (!map.data || !list.data) return null
    const known = new Map(list.data.map((a, i) => [a.key, { a, known: i < list.data.length * 0.12 }]))
    return (map.data.artists ?? []).flatMap((p) => {
      const of = known.get(p.key)
      if (!of) return []
      return [{ key: p.key, name: p.name, genre: of.a.genres[0], style: of.a.style, x: p.p2[0], y: p.p2[1], known: of.known }]
    })
  }, [map.data, map.isError, list.data])
}

/** Who's in My library, for telling them from the rest of the server's. Null when there's no
 * telling to do: it isn't made, or it's all that's being seen. */
export function useInMyLibrary(libraryId: number): Set<number> | null {
  const mine = useMyLibrary(libraryId).data
  const rule = useMemo(() => (mine?.made && !mine.on ? ruleOf(mine.rule) : null), [mine])
  const places = useRulePreview(libraryId, rule).data?.artists
  return useMemo(() => (rule && places ? new Set(places.filter((p) => isIn(rule, p)).map((p) => p.key)) : null), [rule, places])
}

/** What the map shows of a rule, from where the server puts everyone. */
export function skyOf(rule: Rule, places: Place[]): SkyShown {
  const hand = handOf(rule)
  return {
    inside: new Map(places.filter((p) => isIn(rule, p)).map((p) => [p.key, p.degree ?? 0])),
    chosen: rule.way === 'chosen' ? rule.chosen.artists.map((a) => a.key) : [],
    leftOut: [...hand.left_out, ...hand.left_out_alike],
    alike: places.filter((p) => p.why === 'alike').map((p) => p.key),
  }
}
