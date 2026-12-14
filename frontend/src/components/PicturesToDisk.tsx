import { errorMessage } from '../api/client'
import { useOwnLibrary, useWriteAlbumCovers, useWriteArtistPictures } from '../api/hooks'
import { formatCount, formatRelative } from '../format'
import { Dialog } from './Dialog'
import { Button, Help, Notice, Spinner } from './ui'

/** Pictures to disk (admins, a library of Humpback's own): every artist's current picture
 * written into their folder as artist.jpg, and every chosen cover into its album's folder as
 * cover.jpg, each when asked. */
export function PicturesToDisk() {
  const library = useOwnLibrary(true)
  const write = useWriteArtistPictures()
  const writeCovers = useWriteAlbumCovers()
  const now = library.data
  if (library.isPending) return <Spinner />
  if (!now?.folder) return <Notice>Only for a library of music folders.</Notice>
  const last = (now.artist_jpg ?? {}) as { at?: string; requested_at?: string; written?: number; same?: number; skipped?: number }
  const writing = Boolean(last.requested_at && !last.at)
  const lastCovers = (now.cover_jpg ?? {}) as typeof last
  const writingCovers = Boolean(lastCovers.requested_at && !lastCovers.at)
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <span className="min-w-0 flex-1">
          <span className="block font-medium">
            <Help text="Saves each artist’s current picture in their folder as artist.jpg, unless it’s already there. Read-only folders are skipped.">
              Write current pictures as artist.jpg
            </Help>
          </span>
          {writing ? (
            <span className="mt-1 flex items-center gap-2 text-muted" role="status">
              <Spinner small /> Writing…
            </span>
          ) : (
            last.at && (
              <span className="mt-1 block text-muted">
                Last time, {formatRelative(last.at)}: {formatCount(last.written ?? 0)} written, {formatCount(last.same ?? 0)} already there,{' '}
                {formatCount(last.skipped ?? 0)} skipped.
              </span>
            )
          )}
        </span>
        <Button busy={write.isPending} disabled={writing} onClick={() => write.mutate()}>
          Write now
        </Button>
      </div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <span className="min-w-0 flex-1">
          <span className="block font-medium">
            <Help text="Saves each cover you’ve chosen for an album in the album’s folder as cover.jpg, so the folder and other players have it too. An existing cover.jpg is replaced. Albums spread over several folders, and read-only folders, are skipped.">
              Write chosen covers as cover.jpg
            </Help>
          </span>
          {writingCovers ? (
            <span className="mt-1 flex items-center gap-2 text-muted" role="status">
              <Spinner small /> Writing…
            </span>
          ) : (
            lastCovers.at && (
              <span className="mt-1 block text-muted">
                Last time, {formatRelative(lastCovers.at)}: {formatCount(lastCovers.written ?? 0)} written,{' '}
                {formatCount(lastCovers.same ?? 0)} already there, {formatCount(lastCovers.skipped ?? 0)} skipped.
              </span>
            )
          )}
        </span>
        <Button busy={writeCovers.isPending} disabled={writingCovers} aria-label="Write covers now" onClick={() => writeCovers.mutate()}>
          Write now
        </Button>
      </div>
      {writeCovers.isError && <Notice tone="error">{errorMessage(writeCovers.error)}</Notice>}
      {write.isError && <Notice tone="error">{errorMessage(write.error)}</Notice>}
    </div>
  )
}

export function PicturesToDiskDialog({ onClose }: { onClose: () => void }) {
  return (
    <Dialog
      title="Pictures to disk"
      subtitle="The pictures chosen here, written into the music folders, so other players have them too."
      onClose={onClose}
    >
      <PicturesToDisk />
    </Dialog>
  )
}
