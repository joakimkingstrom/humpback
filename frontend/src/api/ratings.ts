import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, unwrap, type Schemas } from './client'
import { libraryKeys } from './library'

export type RateKind = Schemas['RateQueueIn']['kind']
export type RatePool = NonNullable<Schemas['RateQueueIn']['pool']>
export type RateOrder = NonNullable<Schemas['RateQueueIn']['order']>
export type RateItem = Schemas['RateItemOut']

const PAGE = 20
const REFILL_BELOW = 6

type QueueState = {
  /** The settings these items belong to; a change of settings starts a new queue. */
  key: string
  items: RateItem[]
  exhausted: boolean
  error: unknown
}

/**
 * A client-side queue of items to rate. Pages are fetched as it runs low; everything
 * already shown is sent back as `exclude`, so nothing repeats within a session.
 */
export function useRateQueue(
  libraryId: number,
  kind: RateKind,
  pool: RatePool,
  order: RateOrder,
  /** Fetch more while fewer than this many items are in hand. */
  keep = REFILL_BELOW,
  /** Only items with this genre. */
  tagId: number | null = null,
) {
  const key = `${libraryId}|${kind}|${pool}|${order}|${tagId ?? ''}`
  const [state, setState] = useState<QueueState>({ key: '', items: [], exhausted: false, error: null })
  // Bumped when a request finishes without changing the queue (e.g. settings changed while
  // it was in flight), so the effect below looks again.
  const [tick, setTick] = useState(0)
  const inFlight = useRef(false)
  const seen = useRef<{ key: string; keys: Set<number> }>({ key: '', keys: new Set() })

  const fetchPage = useCallback(async () => {
    if (inFlight.current) return
    if (seen.current.key !== key) seen.current = { key, keys: new Set() }
    const shown = seen.current.keys
    inFlight.current = true
    let changed = false
    try {
      const page = await unwrap(
        api.POST('/api/libraries/{library_id}/rate/queue', {
          params: { path: { library_id: libraryId } },
          body: { kind, pool, order, exclude: [...shown].slice(-5000), limit: PAGE, tag_id: tagId },
        }),
      )
      if (seen.current.key !== key) return // settings changed meanwhile
      const fresh = page.filter((i) => !shown.has(i.rating_key))
      fresh.forEach((i) => shown.add(i.rating_key))
      changed = true
      setState((s) => ({
        key,
        items: s.key === key ? [...s.items, ...fresh] : fresh,
        exhausted: page.length < PAGE,
        error: null,
      }))
    } catch (e) {
      if (seen.current.key === key) {
        changed = true
        setState((s) => ({ ...(s.key === key ? s : { key, items: [], exhausted: false }), error: e }))
      }
    } finally {
      inFlight.current = false
      if (!changed) setTick((t) => t + 1)
    }
  }, [key, libraryId, kind, pool, order, tagId])

  const current = state.key === key ? state : { key, items: [], exhausted: false, error: null }

  // First page for new settings, then keep a few items in hand.
  useEffect(() => {
    if (!current.exhausted && !current.error && current.items.length < keep) {
      void fetchPage()
    }
  }, [current.items.length, current.exhausted, current.error, fetchPage, tick, keep])

  /** Take the first `n` items off the queue (rated or skipped). */
  const advance = useCallback((n = 1) => setState((s) => (s.key === key ? { ...s, items: s.items.slice(n) } : s)), [key])
  /** Put an item back at the front (after an undo). */
  const putBack = useCallback(
    (item: RateItem) =>
      setState((s) => (s.key === key ? { ...s, items: [item, ...s.items.filter((i) => i.rating_key !== item.rating_key)] } : s)),
    [key],
  )
  const retry = useCallback(() => {
    setState((s) => ({ ...s, error: null }))
  }, [])

  return {
    items: current.items,
    loading: current.items.length === 0 && !current.exhausted && !current.error,
    exhausted: current.exhausted,
    error: current.error,
    advance,
    putBack,
    retry,
  }
}

export function useRate(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: { rating_key: number; rating: number | null }) =>
      unwrap(api.POST('/api/libraries/{library_id}/ratings', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) }),
  })
}

export function useUndoRating(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/libraries/{library_id}/ratings/undo', { params: { path: { library_id: libraryId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) }),
  })
}

export type RatedKind = 'track' | 'album' | 'artist'
export type RatedItem = Schemas['RatedItemOut']
const RATED_PAGE = 60

/** Everything you've rated, most recently rated first. (Under the library key, so a new
 * rating refreshes it.) */
export function useRated(libraryId: number, kind: RatedKind | null) {
  return useInfiniteQuery({
    queryKey: [...libraryKeys.library(libraryId), 'rated', kind] as const,
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/ratings', {
          params: { path: { library_id: libraryId }, query: { kind: kind ?? undefined, offset: pageParam, limit: RATED_PAGE } },
        }),
      ),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
  })
}

/** Undo your latest rating of one item (repeatable: steps further back). */
export function useUndoItem(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (ratingKey: number) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/ratings/{rating_key}/undo', {
          params: { path: { library_id: libraryId, rating_key: ratingKey } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) }),
  })
}

/** Your rating of one track, album or artist (the quick menu's stars). Under the library key,
 * so a new rating anywhere refreshes it. */
export function useItemRating(libraryId: number, ratingKey: number | null) {
  return useQuery({
    queryKey: [...libraryKeys.library(libraryId), 'rating', ratingKey] as const,
    enabled: ratingKey !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/ratings/{rating_key}', {
          params: { path: { library_id: libraryId, rating_key: ratingKey! } },
        }),
      ),
  })
}
