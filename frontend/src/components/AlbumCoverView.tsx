import { useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { useAlbumCover } from '../api/albumCovers'
import { imageUrl, libraryKeys, useActiveLibrary } from '../api/library'
import { albumBy } from '../format'
import { useReducedMotion } from '../motion'
import { CoverEditor } from '../pages/AlbumCoversPage'
import { Dialog } from './Dialog'
import { Button, Notice, Spinner } from './ui'

type Album = {
  item_key: number
  title: string
  thumb: string | null | undefined
  artist_title?: string | null
  artists?: { item_key: number; title: string }[]
  video?: string | null
}

/**
 * An album's cover that opens larger when clicked, in a card: its video cover when it has
 * one. Server owners can look for a better cover from there (the sources, now and new side
 * by side, Save), without leaving the album. With no cover yet, a click goes straight to
 * finding one (for the owner; for anyone else there's nothing to open).
 */
export function AlbumCoverView({
  libraryId,
  album,
  children,
  className = '',
}: {
  libraryId: number
  album: Album
  children: ReactNode
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const [finding, setFinding] = useState(false)
  const { active } = useActiveLibrary()
  const owner = active?.is_owner ?? false
  const some = Boolean(album.thumb || album.video)
  if (!some && !owner) return <div className={className}>{children}</div>
  const close = () => {
    setOpen(false)
    setFinding(false)
  }
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setFinding(!some)
          setOpen(true)
        }}
        aria-label={some ? `Show ${album.title} larger` : `Find a cover for ${album.title}`}
        className={`block ${some ? 'cursor-zoom-in' : ''} ${className}`}
      >
        {children}
      </button>
      {open && (
        <Dialog
          title={album.title}
          subtitle={albumBy(album) ?? undefined}
          onClose={close}
          // Most of the window, with a margin all round: the cover as big as the height allows
          // (the header, the button, and the padding take about 10.5rem), or the whole editor.
          panelClassName={
            finding
              ? 'h-[calc(100dvh-3rem)] w-[calc(100vw-2rem)] max-w-[120rem]'
              : 'max-h-[calc(100dvh-3rem)] w-[min(calc(100vw-2rem),calc(100dvh-10.5rem))]'
          }
          fill={finding}
        >
          {finding ? (
            <FindCover
              libraryId={libraryId}
              albumKey={album.item_key}
              back={some ? 'The cover' : 'The album'}
              onBack={some ? () => setFinding(false) : close}
            />
          ) : (
            <Large libraryId={libraryId} album={album} onFind={owner ? () => setFinding(true) : null} />
          )}
        </Dialog>
      )}
    </>
  )
}

/** The cover (or its video) as big as fits, and the way to a better one. */
function Large({ libraryId, album, onFind }: { libraryId: number; album: Album; onFind: (() => void) | null }) {
  const reduced = useReducedMotion()
  const src = album.thumb ? imageUrl(libraryId, album.thumb, 1000) : null
  return (
    <div className="space-y-4">
      {album.video ? (
        <video
          src={album.video}
          poster={src ?? undefined}
          aria-label={`Video cover of ${album.title}`}
          controls
          muted
          loop
          playsInline
          autoPlay={!reduced}
          className="aspect-square w-full rounded-lg object-contain"
        />
      ) : (
        src && <img src={src} alt={`Cover of ${album.title}`} className="aspect-square w-full rounded-lg object-contain" />
      )}
      {onFind && (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={onFind}>
            Find a better cover
          </Button>
        </div>
      )}
    </div>
  )
}

/** The album covers page's editor, for this album: back goes to the large cover. */
function FindCover({ libraryId, albumKey, back, onBack }: { libraryId: number; albumKey: number; back: string; onBack: () => void }) {
  const qc = useQueryClient()
  const cover = useAlbumCover(libraryId, albumKey)
  if (cover.isPending) return <Spinner />
  if (cover.isError) return <Notice tone="error">{errorMessage(cover.error)}</Notice>
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <CoverEditor
        libraryId={libraryId}
        album={cover.data}
        back={back}
        onBack={onBack}
        // Filling the dialog: its preview sizes the two covers from the height it gets.
        className="flex-1"
        // The album's page shows the new cover too.
        onSaved={() => void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })}
      />
    </div>
  )
}
