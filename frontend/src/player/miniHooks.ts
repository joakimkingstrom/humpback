import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { keys } from '../api/hooks'
import { serveMini } from './mini'

/** Hear when something's saved in this window. */
export function useOnSaved(told: () => void) {
  const qc = useQueryClient()
  useEffect(() => qc.getMutationCache().subscribe((e) => e.type === 'updated' && e.action.type === 'success' && told()), [qc, told])
}

/** Answer the mini window, and open here the pages it's asked for (in Layout, once). */
export function useServeMiniWindow(navigate: (path: string) => void | Promise<void>) {
  const go = useRef(navigate)
  useEffect(() => {
    go.current = navigate
  })
  const qc = useQueryClient()
  useEffect(
    () =>
      serveMini(
        (path) => void go.current(path),
        // (The person's settings: the DJ, say. What's playing comes back as it changes.)
        () => void qc.invalidateQueries({ queryKey: keys.me, exact: true }),
      ),
    [qc],
  )
}
