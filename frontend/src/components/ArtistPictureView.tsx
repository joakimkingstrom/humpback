import { useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useMe } from '../api/hooks'
import { useArtworkArtist } from '../api/artwork'
import { errorMessage } from '../api/client'
import { imageUrl, libraryKeys, useActiveLibrary } from '../api/library'
import { ArtistEditor } from '../pages/ArtworkPage'
import { Dialog } from './Dialog'
import { Button, Notice, Spinner } from './ui'

type Artist = { item_key: number; title: string; thumb: string | null | undefined }

/**
 * An artist's picture that opens larger when clicked. Server owners can find a better one
 * from there (the sources, now and new side by side, Save), without leaving the
 * artist, as with an album's cover. With no picture yet, a click goes straight to finding one
 * (for the owner; for anyone else there's nothing to open).
 */
export function ArtistPictureView({
  libraryId,
  artist,
  children,
  className = '',
}: {
  libraryId: number
  artist: Artist
  children: ReactNode
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const [finding, setFinding] = useState(false)
  const { active } = useActiveLibrary()
  const owner = active?.is_owner ?? false
  if (!artist.thumb && !owner) return <div className={className}>{children}</div>
  const close = () => {
    setOpen(false)
    setFinding(false)
  }
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setFinding(!artist.thumb)
          setOpen(true)
        }}
        aria-label={artist.thumb ? `Show ${artist.title}’s picture larger` : `Find a picture for ${artist.title}`}
        className={`block ${artist.thumb ? 'cursor-zoom-in' : ''} ${className}`}
      >
        {children}
      </button>
      {open && (
        <Dialog
          title={artist.title}
          onClose={close}
          // As the album cover's: the picture as big as the height allows, or the whole editor.
          panelClassName={
            finding
              ? 'h-[calc(100dvh-3rem)] w-[calc(100vw-2rem)] max-w-[120rem]'
              : 'max-h-[calc(100dvh-3rem)] w-[min(calc(100vw-2rem),calc(100dvh-10.5rem))]'
          }
          fill={finding}
        >
          {finding ? (
            <FindPicture libraryId={libraryId} artistKey={artist.item_key} onBack={artist.thumb ? () => setFinding(false) : close} />
          ) : (
            <Large libraryId={libraryId} artist={artist} onFind={owner ? () => setFinding(true) : null} />
          )}
        </Dialog>
      )}
    </>
  )
}

/** The picture as big as fits, and the way to a better one. */
function Large({ libraryId, artist, onFind }: { libraryId: number; artist: Artist; onFind: (() => void) | null }) {
  const src = artist.thumb ? imageUrl(libraryId, artist.thumb, 1000) : null
  return (
    <div className="space-y-4">
      {src && <img src={src} alt={artist.title} className="aspect-square w-full rounded-lg object-contain" />}
      {onFind && (
        <div className="flex justify-center">
          <Button variant="secondary" onClick={onFind}>
            Find a better picture
          </Button>
        </div>
      )}
    </div>
  )
}

/** The artist pictures page's editor, for this artist: back goes to the large picture. */
function FindPicture({ libraryId, artistKey, onBack }: { libraryId: number; artistKey: number; onBack: () => void }) {
  const qc = useQueryClient()
  const me = useMe()
  const artist = useArtworkArtist(libraryId, artistKey)
  if (artist.isPending) return <Spinner />
  if (artist.isError) return <Notice tone="error">{errorMessage(artist.error)}</Notice>
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <ArtistEditor
        libraryId={libraryId}
        artist={artist.data}
        isAdmin={Boolean(me.data?.is_admin)}
        back="The picture"
        onBack={onBack}
        className="flex-1"
        // The artist's page shows the new picture too.
        onSaved={() => void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })}
      />
    </div>
  )
}
