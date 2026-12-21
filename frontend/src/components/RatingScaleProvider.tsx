import { useMemo, type ReactNode } from 'react'
import { useMe } from '../api/hooks'
import { ScaleContext } from './ratingScale'

/** At the app's root: the signed-in person's way of rating (ratingScale.ts), for every rating
 * below it (half stars where there's nobody signed in, and in tests). */
export function RatingScaleProvider({ children }: { children: ReactNode }) {
  const chosen = useMe().data?.preferences?.ratings
  const scale = chosen?.scale ?? 'half'
  const like = chosen?.like ?? 6
  const value = useMemo(() => ({ scale, like }), [scale, like])
  return <ScaleContext.Provider value={value}>{children}</ScaleContext.Provider>
}
