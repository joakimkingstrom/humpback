import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchExamples, type Example } from '../api/myLibrary'
import { isIn, type Place, type Rule } from './rule'

/** How many tracks the Listen step has. */
const COUNT = 8

/**
 * The wizard's example tracks for a rule, and in the place of those whose artist has been left
 * out, others. `places`: where the rule puts everyone, null until that's known.
 */
export function useExamples(libraryId: number, rule: Rule, places: Map<number, Place> | null) {
  const [list, setList] = useState<Example[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  // (Every track shown so far, not to come again while there are others.)
  const seen = useRef<number[]>([])
  const asking = useRef(false)

  /** Asks for `count` more, and puts them in. */
  const deal = useCallback(
    (from: Rule, count: number, put: (found: Example[]) => void) => {
      if (asking.current) return
      asking.current = true
      fetchExamples(libraryId, from, seen.current, count)
        .then((found) => {
          seen.current.push(...found.map((e) => e.item_key))
          put(found)
          setError(null)
        }, setError)
        .finally(() => {
          asking.current = false
        })
    },
    [libraryId],
  )

  // The first ones, for the rule as it is when the step's opened.
  const [first] = useState(rule)
  useEffect(() => deal(first, COUNT, setList), [deal, first])

  useEffect(() => {
    if (!list || !places) return
    const gone = list.filter((e) => !isIn(rule, places.get(e.artist_key)))
    if (gone.length === 0) return
    deal(rule, gone.length, (found) => setList((now) => (now ?? []).flatMap((e) => (gone.includes(e) ? (found.shift() ?? []) : e))))
  }, [list, places, rule, deal])

  return { list, error, others: () => deal(rule, COUNT, setList) }
}
