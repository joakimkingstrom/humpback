import type { ReactNode } from 'react'
import { useIsOwn } from '../api/library'

/** What only a Plex library has (its radios, its DJs, its metadata to copy): shown unless the
 * library in use is a music folder of Humpback's own. */
export function PlexOnly({ children }: { children: ReactNode }) {
  return useIsOwn() ? null : <>{children}</>
}
