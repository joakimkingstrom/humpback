import { errorMessage } from '../api/client'
import { useCoverTagsPreview } from '../api/coverSongs'
import { useWriteCoverTags } from '../api/files'
import { formatCount } from '../format'
import { PlannedChanges } from './PlexSync'
import { Dialog } from './Dialog'
import { Button, Notice } from './ui'

/**
 * Writing whose song a cover is into the files ("Original artist": ID3's TOPE frame,
 * ORIGINALARTIST in FLAC, Ogg and M4A), from the covers found: check what would change, then
 * write it as one edit (undo it as a whole from the history).
 */
export function CoverTags({ libraryId, canWrite }: { libraryId: number; canWrite: boolean }) {
  const preview = useCoverTagsPreview(libraryId)
  const write = useWriteCoverTags(libraryId)
  const data = preview.data
  return (
    <div className="space-y-3 text-sm">
      <Button variant="secondary" busy={preview.isPending} onClick={() => preview.mutate()}>
        Check what would change
      </Button>
      {preview.isError && <Notice tone="error">{errorMessage(preview.error)}</Notice>}
      {data &&
        (data.changes === 0 ? (
          <Notice>The covers’ files already name their original artists (or no covers are known yet).</Notice>
        ) : (
          <div className="space-y-3">
            <PlannedChanges data={data} />
            {canWrite ? (
              <Button
                variant="primary"
                busy={write.isPending}
                onClick={() => write.mutate(undefined, { onSuccess: () => preview.reset() })}
              >
                Write {formatCount(data.changes)} {data.changes === 1 ? 'change' : 'changes'}
              </Button>
            ) : (
              <Notice>Writing to the files is off, so these can’t be written.</Notice>
            )}
            {write.isError && <Notice tone="error">{errorMessage(write.error)}</Notice>}
          </div>
        ))}
      {write.isSuccess && !data && <Notice>Writing in the background: follow it under History, where it can be undone as a whole.</Notice>}
    </div>
  )
}

/** The editor's Tools → Original artists of covers. */
export function CoverTagsDialog({ libraryId, canWrite, onClose }: { libraryId: number; canWrite: boolean; onClose: () => void }) {
  return (
    <Dialog
      title="Original artists of covers"
      subtitle="For tracks found to be covers of someone else’s (Settings → Services → Music), whose track it is, written into the files: the “Original artist” tag, which Picard and many players show. Only files that say something else are changed, and the whole run can be undone."
      onClose={onClose}
    >
      <CoverTags libraryId={libraryId} canWrite={canWrite} />
    </Dialog>
  )
}
