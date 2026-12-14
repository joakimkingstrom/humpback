import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useEditorSelection, type EditorSelection } from '../api/editor'
import { useFilesSummary } from '../api/files'
import { formatCount } from '../format'
import { TAG_ICON } from '../player/quickMenu'
import { Dialog } from './Dialog'
import { iconButton } from './looks'
import { TagTable } from './TagTable'
import { Tooltip } from './Tooltip'
import { Notice, Spinner } from './ui'

/** The tags of what's chosen: every tag of its files, to edit. */
export function ChosenTags({
  libraryId,
  canWrite,
  selection,
  empty = 'No music files here.',
}: {
  libraryId: number
  canWrite: boolean
  selection: EditorSelection | null
  /** Said when none of its files are in the music folders. */
  empty?: string
}) {
  const found = useEditorSelection(libraryId, selection)
  if (selection === null) return <p className="text-sm text-muted">Choose albums or folders on the left to see every tag in their files.</p>
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { files, unread, more } = found.data
  return (
    <div className="space-y-3">
      {unread > 0 && (
        <p className="flex items-center gap-2 text-sm text-muted" role="status">
          <Spinner small /> Reading every tag of {formatCount(unread)} {unread === 1 ? 'file' : 'files'}…
        </p>
      )}
      {more && <Notice>Only the first {formatCount(files.length)} files are here: choose fewer to see the rest.</Notice>}
      {files.length === 0 ? (
        <p className="text-sm text-muted">{empty}</p>
      ) : (
        <TagTable key={JSON.stringify(selection)} libraryId={libraryId} files={files} canWrite={canWrite} />
      )}
    </div>
  )
}

/** The tag editor for an artist's, an album's or a track's files (server owners, Explore). */
export function EditTagsDialog({
  libraryId,
  title,
  selection,
  onClose,
}: {
  libraryId: number
  title: string
  selection: EditorSelection
  onClose: () => void
}) {
  const summary = useFilesSummary(libraryId)
  return (
    <Dialog
      title={`Edit tags: ${title}`}
      subtitle="Every tag in its files."
      onClose={onClose}
      panelClassName="max-h-[90dvh] w-full max-w-6xl"
    >
      {summary.isPending ? (
        <Spinner />
      ) : summary.isError ? (
        <Notice tone="error">{errorMessage(summary.error)}</Notice>
      ) : (
        <ChosenTags
          libraryId={libraryId}
          canWrite={summary.data.tag_editing}
          selection={selection}
          empty="None of its files are in your music folders: a friend’s music can’t be edited here."
        />
      )}
    </Dialog>
  )
}

/** An icon button that opens the tag editor for an artist's or an album's files. */
export function EditTagsButton({
  libraryId,
  title,
  selection,
  className = iconButton,
}: {
  libraryId: number
  title: string
  selection: EditorSelection
  className?: string
}) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Tooltip content="Edit tags">
        <button type="button" aria-label={`Edit the tags of ${title}`} onClick={() => setOpen(true)} className={className}>
          <svg
            viewBox="0 0 24 24"
            className="size-4"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d={TAG_ICON} />
          </svg>
        </button>
      </Tooltip>
      {open && <EditTagsDialog libraryId={libraryId} title={title} selection={selection} onClose={() => setOpen(false)} />}
    </>
  )
}
