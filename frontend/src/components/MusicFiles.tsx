import { Link } from 'react-router'
import { type Schemas } from '../api/client'
import { useState } from 'react'
import { useAlbumFiles, useFilesSummary, type TrackFile } from '../api/files'
import { MusicBrainzLookup } from './MusicBrainzLookup'
import { AlbumArtworkCard } from './FileArtwork'
import { JobStop } from './JobStop'
import { AlbumNfo } from './NfoCards'
import { RenameFiles } from './RenameFiles'
import { EditTagsDialog } from './EditTagsDialog'
import { TagHistory } from './TagEditor'
import { formatCount, formatDuration } from '../format'
import { Tooltip } from './Tooltip'
import { Button, Card } from './ui'

/** A scan of the music folder under way: how far it's got, and stopping it. Without the
 * scan job itself (`active`: before the library's first reading has one to show), how far it
 * has got from the library's own `status` and `progress`, and no stopping. With `folders`
 * (several music folders), it says which one it's reading. */
export function ScanProgress({
  active,
  status,
  progress,
  folders,
}: {
  active?: NonNullable<Schemas['FilesSummaryOut']['active']> | null
  status?: string | null
  progress?: Record<string, unknown> | null
  folders?: { id: number; path: string }[]
}) {
  const {
    done = 0,
    total = 0,
    step,
    folder,
  } = (active?.progress ?? progress ?? {}) as { done?: number; total?: number; step?: string; folder?: number }
  const now = active?.status ?? status
  const reading = now === 'running' ? folders?.find((f) => f.id === folder) : undefined
  return (
    <div className="space-y-2" aria-live="polite">
      <p>
        {now === 'queued' ? (
          'Waiting for the worker…'
        ) : reading ? (
          <>
            Scanning <span className="font-mono">{reading.path}</span>…
          </>
        ) : (
          'Scanning…'
        )}{' '}
        {now === 'running' && step && !reading && <span className="text-muted">{step} </span>}
        {total > 0 && (
          <span className="text-muted tabular-nums">
            {formatCount(done)} / {formatCount(total)}
          </span>
        )}
      </p>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-surface-2"
        role="progressbar"
        aria-label="Scanning the music"
        aria-valuemin={0}
        aria-valuemax={total || undefined}
        aria-valuenow={total ? done : undefined}
      >
        <div
          className={`h-full rounded-full bg-accent ${total ? '' : 'w-1/4 animate-pulse'}`}
          style={total ? { width: `${(done / total) * 100}%` } : undefined}
        />
      </div>
      {active && (
        <JobStop
          kind="files"
          jobId={active.id}
          requested={active.stop_requested}
          what="the scan"
          keeps="Stop keeps the files scanned so far; the next scan does the rest."
        />
      )}
    </div>
  )
}

const COLUMNS: [keyof TrackFile['plex'] & string, string][] = [
  ['track', '#'],
  ['title', 'Title'],
  ['artist', 'Artist'],
  ['albumartist', 'Album artist'],
  ['album', 'Album'],
  ['year', 'Year'],
  ['genre', 'Genre'],
]

function show(value: unknown): string {
  if (value === null || value === undefined || value === '') return '–'
  return Array.isArray(value) ? value.join(', ') || '–' : String(value)
}

function fileValue(file: TrackFile, field: string): unknown {
  const tags = file.tags as Record<string, unknown>
  return field === 'year' ? (typeof tags.date === 'string' ? tags.date.slice(0, 4) : null) : tags[field]
}

/** An album's songs with the tags in their files, where they differ from Plex highlighted. */
export function AlbumFiles({ libraryId, albumKey }: { libraryId: number; albumKey: number }) {
  const files = useAlbumFiles(libraryId, albumKey, true)
  const summary = useFilesSummary(libraryId)
  const [editing, setEditing] = useState(false)
  // The MusicBrainz dialog: closed, open (a search), or open on a release (from album.nfo).
  const [lookup, setLookup] = useState<false | { releaseId?: string }>(false)
  const [renaming, setRenaming] = useState(false)
  if (files.isPending) return null
  if (files.isError) return null // not the owner (403), or nothing to show
  const { tracks, scanned } = files.data
  // (Its own folder has to allow it too: Settings → Library → Folders.)
  const allowed = Boolean(summary.data?.tag_editing) && !files.data.read_only
  const different = tracks.filter((t) => t.differences.length > 0).length
  const withFiles = tracks.filter((t) => t.file_id && !t.error)
  const canEdit = allowed && withFiles.length > 0
  const differ = different ? `${different} of ${tracks.length} tracks are different from the library` : 'Same as the library'
  return (
    <div className="space-y-4">
      {renaming && (
        <RenameFiles libraryId={libraryId} scope="album" scopeKey={albumKey} canWrite={allowed} onClose={() => setRenaming(false)} />
      )}
      {lookup && (
        <MusicBrainzLookup
          libraryId={libraryId}
          albumKey={albumKey}
          album={String(tracks[0]?.plex.album ?? '')}
          artist={String(tracks[0]?.plex.albumartist ?? '')}
          fileCount={withFiles.length}
          canWrite={allowed}
          onClose={() => setLookup(false)}
          releaseId={lookup.releaseId}
        />
      )}
      <Card
        title="Tags in the files"
        collapsible="album-tags"
        summary={scanned ? <span className={`text-xs ${different ? 'text-warn' : 'text-muted'}`}>{differ}</span> : undefined}
        action={
          scanned ? (
            <span className="flex items-center gap-3">
              <span className="text-xs text-muted">{differ}</span>
              {withFiles.length > 0 && (
                <>
                  <Button variant="secondary" size="sm" onClick={() => setLookup({})}>
                    MusicBrainz…
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => setRenaming(true)}>
                    Rename…
                  </Button>
                </>
              )}
              {canEdit && (
                <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>
                  Edit tags
                </Button>
              )}
            </span>
          ) : undefined
        }
      >
        {editing && (
          <EditTagsDialog
            libraryId={libraryId}
            title={String(tracks[0]?.plex.album ?? 'the album')}
            selection={{ album_keys: [albumKey] }}
            onClose={() => setEditing(false)}
          />
        )}
        {!scanned ? (
          <p className="text-sm text-muted">
            Scan your music folder (
            <Link to="/settings/common/library/folders" className="text-accent underline">
              Settings → Library → Folders
            </Link>
            ) to see the tags in these tracks' files.
          </p>
        ) : (
          <div className="-mx-5 overflow-x-auto px-5">
            <table className="w-full min-w-[40rem] text-sm">
              <thead className="text-left text-xs uppercase tracking-wider text-muted">
                <tr>
                  {COLUMNS.map(([key, label]) => (
                    <th key={key} className="px-2 pb-2 font-semibold">
                      {label}
                    </th>
                  ))}
                  <th className="px-2 pb-2 font-semibold">File</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {tracks.map((t) => (
                  <tr key={t.item_key} className="align-top">
                    {t.file === null || t.error ? (
                      <td colSpan={COLUMNS.length + 1} className="px-2 py-2 text-muted">
                        {show(t.plex.title)}: {t.error ?? 'no file found for this track (is it in the music folder?)'}
                      </td>
                    ) : (
                      <>
                        {COLUMNS.map(([key]) => {
                          const differs = t.differences.includes(key)
                          const value = show(fileValue(t, key))
                          return (
                            <td key={key} className="max-w-48 px-2 py-2">
                              {differs ? (
                                <Tooltip content={`Library: ${show(t.plex[key])}`}>
                                  <span
                                    className="rounded bg-warn/15 px-1 text-warn"
                                    aria-label={`${value} (library: ${show(t.plex[key])})`}
                                  >
                                    {value}
                                  </span>
                                </Tooltip>
                              ) : (
                                <span className="break-words">{value}</span>
                              )}
                            </td>
                          )
                        })}
                        <td className="px-2 py-2 text-xs text-muted">
                          <span className="block max-w-56 truncate font-mono" title={t.file}>
                            {t.file}
                          </span>
                          {t.format?.toUpperCase()}
                          {t.duration_ms ? ` · ${formatDuration(t.duration_ms)}` : ''}
                          {t.has_cover ? ' · cover' : ''}
                        </td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-xs text-muted">
              Highlighted: different from the library (hover to see the library's value).
              {!allowed && (
                <>
                  {' '}
                  {files.data.read_only
                    ? 'This album’s music folder is read-only. To edit tags, allow it in'
                    : 'To edit tags, allow it in'}{' '}
                  <Link to="/settings/common/library/folders" className="underline">
                    Settings → Library → Folders
                  </Link>
                  .
                </>
              )}
            </p>
          </div>
        )}
      </Card>
      <AlbumArtworkCard libraryId={libraryId} albumKey={albumKey} canWrite={allowed} />
      <AlbumNfo libraryId={libraryId} albumKey={albumKey} onApplyRelease={(releaseId) => setLookup({ releaseId })} />
      <TagHistory libraryId={libraryId} album={albumKey} collapsible="album-tag-history" />
    </div>
  )
}

/** An artist's files: rename them into folders (server owners, once scanned). */
export function ArtistFiles({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const summary = useFilesSummary(libraryId)
  const [renaming, setRenaming] = useState(false)
  if (!summary.data?.mapped || !summary.data.files) return null
  return (
    <Card
      help="Rename this artist's files into folders, or edit their tags album by album."
      title="Tags in the files"
      // Closed until opened, as on album pages.
      collapsible="artist-tags"
      action={
        <span className="flex gap-2">
          <Button variant="secondary" size="sm" onClick={() => setRenaming(true)}>
            Rename files…
          </Button>
        </span>
      }
    >
      {renaming && (
        <RenameFiles
          libraryId={libraryId}
          scope="artist"
          scopeKey={artistKey}
          canWrite={summary.data.tag_editing}
          onClose={() => setRenaming(false)}
        />
      )}
    </Card>
  )
}
