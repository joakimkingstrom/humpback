import { useState, type ReactNode } from 'react'
import { Dialog } from '../components/Dialog'
import { LibraryMap } from './LibraryMap'
import type { SkyArtist, SkyShown } from './sky'

/** The map as large as the window, to choose on: closer in with a wheel or two fingers, and a
 * tap on an artist brings up what can be done with them (`children`, by their key). */
export function MapChooser({
  artists,
  shown,
  onClose,
  children,
}: {
  artists: SkyArtist[]
  shown: SkyShown | null
  onClose: () => void
  children: (key: number) => ReactNode
}) {
  const [at, setAt] = useState<SkyArtist | null>(null)
  return (
    <Dialog
      title="Choose on the map"
      subtitle="Zoom in, then select an artist."
      onClose={onClose}
      fill
      panelClassName="bg-surface! h-dvh w-full max-w-[96rem] max-sm:rounded-none sm:h-[calc(100dvh-2rem)]"
    >
      <LibraryMap artists={artists} shown={shown} roomy onPick={setAt} className="min-h-0 flex-1" />
      <div aria-live="polite" className="flex min-h-14 items-center gap-3 pt-3 text-sm">
        {at ? (
          <>
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">{at.name}</p>
              {at.style && <p className="truncate text-xs text-muted">{at.style}</p>}
            </div>
            <div className="flex shrink-0 items-center gap-1">{children(at.key)}</div>
          </>
        ) : (
          <p className="text-muted">Nobody selected yet.</p>
        )}
      </div>
    </Dialog>
  )
}
