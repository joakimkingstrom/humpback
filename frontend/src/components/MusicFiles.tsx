import { PlexOnly } from './PlexOnly'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useState } from 'react'
import { useAlbumFiles, useFilesSummary, useSetTagEditing, useStartScan, type TrackFile } from '../api/files'
import { MusicBrainzLookup } from './MusicBrainzLookup'
import { AlbumArtworkCard } from './FileArtwork'
import { JobStop } from './JobStop'
import { AlbumNfo } from './NfoCards'
import { PlexSync } from './PlexSync'
import { RenameFiles } from './RenameFiles'
import { TagEditor, TagHistory } from './TagEditor'
import { formatCount, formatDuration, formatRelative } from '../format'
import { Tooltip } from './Tooltip'
import { Button, Card, Notice, Spinner } from './ui'

/** A scan of the music folder under way: how far it's got, and stopping it. */
export function ScanProgress({ active }: { active: NonNullable<Schemas['FilesSummaryOut']['active']> }) {
  const { done = 0, total = 0, step } = (active.progress ?? {}) as { done?: number; total?: number; step?: string }
  return (
    <div className="space-y-2" aria-live="polite">
      <p>
        {active.status === 'queued' ? 'Waiting for the worker…' : 'Scanning…'}{' '}
        {active.status === 'running' && step && <span className="text-muted">{step} </span>}
        {total > 0 && (
          <span className="text-muted tabular-nums">
            {formatCount(done)} / {formatCount(total)}
          </span>
        )}
      </p>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div
          className={`h-full rounded-full bg-accent ${total ? '' : 'w-1/4 animate-pulse'}`}
          style={total ? { width: `${(done / total) * 100}%` } : undefined}
        />
      </div>
      <JobStop
        kind="files"
        jobId={active.id}
        requested={active.stop_requested}
        what="the scan"
        keeps="Stop keeps the files read so far; the next scan reads the rest."
      />
    </div>
  )
}

/** Scanning the music folder's tags (in the worker), with progress and the last result. */
export function ScanCard({ serverId }: { serverId: number }) {
  const summary = useFilesSummary(serverId)
  const start = useStartScan(serverId)
  const setEditing = useSetTagEditing(serverId)
  if (summary.isPending) return <Spinner />
  if (summary.isError) return <Notice tone="error">{errorMessage(summary.error)}</Notice>
  const s = summary.data
  const active = s.active
  return (
    <Card title="Folder scans">
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          The worker reads the music folder: every music file's tags (so album pages can show them), and the lyrics, .nfo files, cover and
          artist images, and video covers beside them. Nothing is changed in the files. Later scans only read new and changed files.
        </p>
        {!s.mapped ? (
          <Notice>Set up the music folder first.</Notice>
        ) : active ? (
          <ScanProgress active={active} />
        ) : (
          <>
            {s.files > 0 && (
              <p>
                {formatCount(s.files)} files, {formatCount(s.matched)} of them tracks in the library
                {s.errors > 0 && <span className="text-danger">; {formatCount(s.errors)} couldn't be read</span>}.
              </p>
            )}
            {s.last?.status === 'failed' &&
              (s.last.stop_requested ? (
                <p className="text-xs text-muted">{s.last.error}</p>
              ) : (
                <Notice tone="error">The last scan stopped: {s.last.error}</Notice>
              ))}
            {s.last?.status === 'succeeded' && s.last.finished_at && (
              <p className="text-xs text-muted">
                Last scanned {formatRelative(s.last.finished_at)}
                {videoCovers(s.last.stats)}.
              </p>
            )}
            <Button variant="primary" busy={start.isPending} onClick={() => start.mutate()}>
              {s.files ? 'Scan again' : 'Scan the music folder'}
            </Button>
          </>
        )}
        {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
        {s.mapped && (
          <div className="space-y-1 border-t border-border pt-3">
            <label className="flex items-center gap-2 font-medium">
              <input
                type="checkbox"
                checked={s.tag_editing}
                disabled={setEditing.isPending}
                onChange={(e) => setEditing.mutate(e.target.checked)}
              />
              Allow changing files (tags, names, and folders)
            </label>
            <p className="text-xs text-muted">
              Lets Humpback change your music files: edit tags, write a MusicBrainz release (or, with a Plex server, Plex's metadata) into
              them, and rename or move them. Changes are made by the worker after you've reviewed them; every change is recorded and can be
              undone, and nothing changed elsewhere is overwritten.
            </p>
            {setEditing.isError && <Notice tone="error">{errorMessage(setEditing.error)}</Notice>}
          </div>
        )}
      </div>
    </Card>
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

/** ", with 3 video covers": what the last scan found besides songs (cover.mp4...). */
function videoCovers(stats: Record<string, unknown>) {
  const n = Number(stats.videos ?? 0)
  return n > 0 ? `, with ${formatCount(n)} video ${n === 1 ? 'cover' : 'covers'}` : ''
}

/** An album's songs with the tags in their files, where they differ from Plex highlighted. */
export function AlbumFiles({ serverId, albumKey }: { serverId: number; albumKey: number }) {
  const files = useAlbumFiles(serverId, albumKey, true)
  const summary = useFilesSummary(serverId)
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
  const differ = different ? `${different} of ${tracks.length} tracks differ from the library` : 'Same as the library'
  return (
    <div className="space-y-4">
      {renaming && (
        <RenameFiles serverId={serverId} scope="album" scopeKey={albumKey} canWrite={allowed} onClose={() => setRenaming(false)} />
      )}
      {lookup && (
        <MusicBrainzLookup
          serverId={serverId}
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
              {withFiles.length > 0 && !editing && (
                <>
                  <Button variant="secondary" size="sm" onClick={() => setLookup({})}>
                    MusicBrainz…
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => setRenaming(true)}>
                    Rename…
                  </Button>
                </>
              )}
              {canEdit && !editing && (
                <Button variant="secondary" size="sm" onClick={() => setEditing(true)}>
                  Edit tags
                </Button>
              )}
            </span>
          ) : undefined
        }
      >
        {editing ? (
          <TagEditor serverId={serverId} tracks={tracks} onClose={() => setEditing(false)} />
        ) : !scanned ? (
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
                  <tr key={t.rating_key} className="align-top">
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
              Highlighted: different from the library (hover for the library's value).
              {!allowed && (
                <>
                  {' '}
                  {files.data.read_only
                    ? 'This album’s music folder is read only. To edit tags, allow it in'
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
      <AlbumArtworkCard serverId={serverId} albumKey={albumKey} canWrite={allowed} />
      <AlbumNfo serverId={serverId} albumKey={albumKey} onApplyRelease={(releaseId) => setLookup({ releaseId })} />
      <TagHistory serverId={serverId} album={albumKey} collapsible="album-tag-history" />
    </div>
  )
}

/** An artist's files: make their tags match Plex (server owners, once scanned). */
export function ArtistFiles({ serverId, artistKey }: { serverId: number; artistKey: number }) {
  const summary = useFilesSummary(serverId)
  const [open, setOpen] = useState(false)
  const [renaming, setRenaming] = useState(false)
  if (!summary.data?.mapped || !summary.data.files) return null
  return (
    <Card
      title="Tags in the files"
      // Closed until opened, as on album pages.
      collapsible="artist-tags"
      action={
        <span className="flex gap-2">
          <Button variant="secondary" size="sm" onClick={() => setRenaming(true)}>
            Rename files…
          </Button>
          {!open && (
            <PlexOnly>
              <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>
                Take tags from Plex…
              </Button>
            </PlexOnly>
          )}
        </span>
      }
    >
      {open ? (
        <PlexSync serverId={serverId} scope="artist" scopeKey={artistKey} canWrite={summary.data.tag_editing} />
      ) : (
        <p className="text-sm text-muted">Rename this artist's files into folders, or edit their tags album by album.</p>
      )}
      {renaming && (
        <RenameFiles
          serverId={serverId}
          scope="artist"
          scopeKey={artistKey}
          canWrite={summary.data.tag_editing}
          onClose={() => setRenaming(false)}
        />
      )}
    </Card>
  )
}
