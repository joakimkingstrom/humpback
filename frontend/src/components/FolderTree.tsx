import { useState, type MouseEvent } from 'react'
import { folderKey, useEditorFolders, type EditorFolder } from '../api/editor'
import { errorMessage } from '../api/client'
import { formatCount } from '../format'
import { Spinner } from './ui'

/**
 * The music folders as folders, opened one level at a time. Clicking a folder chooses it
 * (and everything in it); with Ctrl or ⌘ it's added to what's chosen.
 */
export function FolderTree({
  libraryId,
  chosen,
  onChoose,
}: {
  libraryId: number
  chosen: Set<string>
  onChoose: (folder: EditorFolder, add: boolean) => void
}) {
  return (
    <div role="tree" aria-label="Music folders" className="rounded-xl border border-border bg-surface p-1 text-sm">
      <Level libraryId={libraryId} folderId={null} path="" chosen={chosen} onChoose={onChoose} depth={0} />
    </div>
  )
}

function Level({
  libraryId,
  folderId,
  path,
  chosen,
  onChoose,
  depth,
}: {
  libraryId: number
  folderId: number | null
  path: string
  chosen: Set<string>
  onChoose: (folder: EditorFolder, add: boolean) => void
  depth: number
}) {
  const level = useEditorFolders(libraryId, folderId, path)
  if (level.isPending)
    return (
      <div style={{ paddingLeft: `${depth * 1}rem` }} className="px-2 py-1">
        <Spinner small />
      </div>
    )
  if (level.isError) return <p className="px-2 py-1 text-xs text-danger">{errorMessage(level.error)}</p>
  return (
    <ul role="group">
      {level.data.folders.map((f) => (
        <Node key={folderKey(f)} libraryId={libraryId} folder={f} chosen={chosen} onChoose={onChoose} depth={depth} />
      ))}
      {depth > 0 && level.data.files > 0 && (
        <li className="py-0.5 text-xs text-muted" style={{ paddingLeft: `${depth + 1.75}rem` }}>
          {formatCount(level.data.files)} {level.data.files === 1 ? 'file' : 'files'} here
        </li>
      )}
    </ul>
  )
}

function Node({
  libraryId,
  folder,
  chosen,
  onChoose,
  depth,
}: {
  libraryId: number
  folder: EditorFolder
  chosen: Set<string>
  onChoose: (folder: EditorFolder, add: boolean) => void
  depth: number
}) {
  const [open, setOpen] = useState(depth === 0)
  const on = chosen.has(folderKey(folder))
  return (
    <li role="treeitem" aria-expanded={open} aria-selected={on}>
      <div
        className={`flex items-center gap-1 rounded-lg pr-2 ${on ? 'bg-accent/15' : 'hover:bg-surface-2'}`}
        style={{ paddingLeft: `${depth}rem` }}
      >
        <button
          type="button"
          aria-label={open ? `Close ${folder.name}` : `Open ${folder.name}`}
          onClick={() => setOpen((o) => !o)}
          className="rounded p-1 text-muted hover:text-text"
        >
          <svg viewBox="0 0 16 16" className={`size-3.5 transition-transform ${open ? 'rotate-90' : ''}`} aria-hidden>
            <path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
        <button
          type="button"
          onClick={(e: MouseEvent) => onChoose(folder, e.metaKey || e.ctrlKey)}
          className="flex min-w-0 flex-1 items-baseline gap-2 py-1 text-left"
        >
          <span className={`truncate ${depth === 0 ? 'font-mono text-xs' : ''}`} title={folder.name}>
            {folder.name}
          </span>
          <span className="ml-auto shrink-0 text-xs text-muted tabular-nums">{formatCount(folder.files)}</span>
        </button>
      </div>
      {open && (
        <Level libraryId={libraryId} folderId={folder.folder_id} path={folder.path} chosen={chosen} onChoose={onChoose} depth={depth + 1} />
      )}
    </li>
  )
}
