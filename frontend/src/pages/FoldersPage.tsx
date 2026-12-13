import { useState } from 'react'
import { useFolderSettings, useSetFolderSettings } from '../api/artwork'
import { errorMessage, type Schemas } from '../api/client'
import { useFilesSummary } from '../api/files'
import {
  useMusicFolder,
  useOwnLibrary,
  useReadOwnLibrary,
  useSetOwnSettings,
  useSetPicturePick,
  useWriteAlbumCovers,
  useWriteArtistPictures,
} from '../api/hooks'
import { useConfirm } from '../components/Confirm'
import { Dialog } from '../components/Dialog'
import { CountTiles } from '../components/library'
import { fieldClass, iconButton } from '../components/looks'
import { ScanProgress } from '../components/MusicFiles'
import { Select } from '../components/Select'
import { Switch } from '../components/Switch'
import { Tooltip } from '../components/Tooltip'
import { Button, Card, Help, Notice, Spinner } from '../components/ui'
import { formatCount, formatRelative } from '../format'
import { ARTIST_PICTURES, COVER_SIZES, type CoverPx } from './LibrariesPage'

type Folder = Schemas['MusicFolderOut']

const Icon = ({ d }: { d: string }) => (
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
    <path d={d} />
  </svg>
)
const READ_AGAIN = 'M4 12a8 8 0 0 1 14-5.3L20 9M20 4v5h-5M20 12a8 8 0 0 1-14 5.3L4 15M4 20v-5h5'
const TAKE_OUT = 'M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3'
const SETTINGS = 'M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4'

const MOUNT =
  'The folder has to be mounted in the worker (and in the media service, to play from it) at this path. In Docker, set MUSIC_MOUNT_2 or MUSIC_MOUNT_3 in .env: they’re mounted at /music2 and /music3.'

const EVERY: { value: 24 | 168 | 720; label: string }[] = [
  { value: 24, label: 'Daily' },
  { value: 168, label: 'Weekly' },
  { value: 720, label: 'Monthly' },
]

/** One folder's own settings, in a dialog: whether it's scanned automatically, whether the
 * actions on import run for what's new in it, and whether its files may be changed. */
function FolderDialog({ folder, isFirst, busy, onClose }: { folder: Folder; isFirst: boolean; busy: boolean; onClose: () => void }) {
  const change = useMusicFolder()
  const [name, setName] = useState(folder.name)
  const typed = name.trim()
  return (
    <Dialog title={`Settings for ${folder.path}`} onClose={onClose} panelClassName="max-h-[90dvh] w-full max-w-lg">
      <div className="space-y-4 text-sm">
        <form
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (typed && typed !== folder.name) change.mutate({ rename: folder.id, name: typed })
          }}
        >
          <label className="min-w-0 flex-1">
            <span className="mb-1 block font-medium">Name</span>
            <input type="text" value={name} maxLength={255} onChange={(e) => setName(e.target.value)} className={`w-full ${fieldClass}`} />
          </label>
          <Button type="submit" disabled={!typed || typed === folder.name} busy={change.isPending}>
            Save
          </Button>
        </form>
        <div className="flex items-start justify-between gap-4">
          <span id="folder-scan-auto">
            <span className="block font-medium">
              <Help text="Quick scans: every minute, Humpback looks at which folders in here have changed (not at the files), and reads what’s in those. Re-scans: as often as is set for the library, every file is looked at, which finds what a quick scan can’t, such as tags changed by another program. Off, this folder is only read when you press Re-scan.">
                Quick scans and re-scans
              </Help>
            </span>
          </span>
          <Switch
            on={Boolean(folder.scan_auto)}
            labelledBy="folder-scan-auto"
            disabled={change.isPending}
            onChange={(on) => change.mutate({ auto: folder.id, on })}
          />
        </div>
        <div className="flex items-start justify-between gap-4">
          <span id="folder-actions">
            <span className="block font-medium">
              <Help text="What you’ve chosen under Actions on import (logos, covers, lyrics) is done for artists and albums new in this folder, after each scan. Off, what arrives here is only read.">
                Actions on import
              </Help>
            </span>
          </span>
          <Switch
            on={folder.new_music !== false}
            labelledBy="folder-actions"
            disabled={change.isPending}
            onChange={(on) => change.mutate({ actions: folder.id, on })}
          />
        </div>
        <div className="flex items-start justify-between gap-4">
          <span id="folder-allow-changes">
            <span className="block font-medium">
              <Help text="Lets Humpback change the music files in this folder: edit tags, write a MusicBrainz release into them, rename or move them, and save pictures and lyrics beside them. Changes are made by the worker after you’ve reviewed them; every change is recorded and can be undone. Off, the folder is only ever read.">
                Allow changing files (tags, names, and folders)
              </Help>
            </span>
          </span>
          <Switch
            on={folder.tag_editing}
            labelledBy="folder-allow-changes"
            disabled={change.isPending}
            onChange={(on) => change.mutate({ allow: folder.id, on })}
          />
        </div>
        {!isFirst && (
          <div className="flex items-start justify-between gap-4">
            <span>
              <span className="block font-medium">
                <Help text="When two folders have the same track of the same release, the first folder’s file is the one played. The library is read again afterwards.">
                  Put this folder first
                </Help>
              </span>
            </span>
            <Button disabled={busy || change.isPending} onClick={() => change.mutate({ first: folder.id })}>
              Put first
            </Button>
          </div>
        )}
        {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
      </div>
    </Dialog>
  )
}

/** Common → Library → Folders (admins, a library of Humpback's own): the music folders, each
 * with how many files were read from it, its settings, reading it again and taking it out;
 * adding another; and how the last reading went. They make one library. */
export function FoldersCard({ libraryId }: { libraryId?: number }) {
  const library = useOwnLibrary(true)
  const now = library.data
  const busy = now?.scan_status === 'queued' || now?.scan_status === 'running'
  const summary = useFilesSummary(libraryId, { reading: busy }).data
  const read = useReadOwnLibrary()
  const change = useMusicFolder()
  const [path, setPath] = useState('')
  // (Another folder: its field shows once "Add new folder" is pressed.)
  const [adding, setAdding] = useState(false)
  const [open, setOpen] = useState<number | null>(null)
  const [ask, confirm] = useConfirm()
  const folders = now?.folders ?? []
  const typed = path.trim()
  const fits = typed.startsWith('/') && typed.length > 1
  const settings = folders.find((f) => f.id === open)
  return (
    <Card
      help="The library is read straight from the music folders, by the files’ tags. Everyone here sees it, plays from it, and has their own ratings and plays on it. Several folders make one library: an artist with albums in two is one artist, and when two have the same track of the same release, the earlier folder’s file is the one played."
      title="Folders"
      action={
        folders.length > 0 && (
          <Button size="sm" aria-expanded={adding} onClick={() => setAdding((on) => !on)} disabled={busy && !adding}>
            Add new folder
          </Button>
        )
      }
    >
      <div className="space-y-4 text-sm">
        {library.isPending ? (
          <Spinner small />
        ) : library.isError ? (
          <Notice tone="error">{errorMessage(library.error)}</Notice>
        ) : (
          <>
            {folders.length > 0 && (
              <ul className="divide-y divide-border">
                {folders.map((f, i) => (
                  <li key={f.id} className="flex items-center gap-2 py-2">
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">
                        <span className="font-medium">{f.name}</span> <span className="font-mono text-muted">{f.path}</span>
                      </span>
                      <span className="block text-muted">
                        {formatCount(f.files)} {f.files === 1 ? 'file' : 'files'}
                        {i === 0 && folders.length > 1 ? ' · the first' : ''}
                        {f.tag_editing ? ' · files can be changed' : ' · read only'}
                        {f.scan_auto ? ' · quick scans and re-scans' : ''}
                        {folders.length > 1 && f.scanned_at ? ` · read ${formatRelative(f.scanned_at)}` : ''}
                      </span>
                    </span>
                    <Tooltip content="This folder’s settings">
                      <button type="button" aria-label={`Settings for ${f.path}`} onClick={() => setOpen(f.id)} className={iconButton}>
                        <Icon d={SETTINGS} />
                      </button>
                    </Tooltip>
                    <Tooltip content="Re-scan this folder">
                      <button
                        type="button"
                        aria-label={`Read ${f.path} again`}
                        disabled={busy || change.isPending}
                        onClick={() => change.mutate({ scan: f.id })}
                        className={iconButton}
                      >
                        <Icon d={READ_AGAIN} />
                      </button>
                    </Tooltip>
                    {folders.length > 1 && (
                      <Tooltip content="Take this folder out of the library">
                        <button
                          type="button"
                          aria-label={`Take ${f.path} out of the library`}
                          disabled={busy || change.isPending}
                          onClick={() =>
                            ask({
                              title: `Take ${f.path} out of the library?`,
                              body: 'Its files stay where they are. Its tracks leave the library; their ratings and play counts are kept, and come back if the folder does.',
                              yes: 'Take it out',
                              danger: true,
                              then: () => change.mutate({ remove: f.id }),
                            })
                          }
                          className={iconButton}
                        >
                          <Icon d={TAKE_OUT} />
                        </button>
                      </Tooltip>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {folders.length === 0 ? (
              <form
                className="flex flex-wrap items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (fits) read.mutate({ folder: typed }, { onSuccess: () => setPath('') })
                }}
              >
                <label className="min-w-0 flex-1">
                  <span className="mb-1 block font-medium">The music folder, as the worker sees it</span>
                  <Tooltip content={MOUNT} className="w-full">
                    <input
                      type="text"
                      value={path}
                      placeholder="/music"
                      spellCheck={false}
                      autoComplete="off"
                      onChange={(e) => setPath(e.target.value)}
                      className={`w-full font-mono ${fieldClass}`}
                    />
                  </Tooltip>
                </label>
                <Tooltip content={MOUNT}>
                  <Button type="submit" variant="primary" disabled={!fits || busy} busy={read.isPending}>
                    Read the folder
                  </Button>
                </Tooltip>
              </form>
            ) : (
              adding && (
                <form
                  className="flex flex-wrap items-center gap-2"
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (fits)
                      change.mutate(
                        { path: typed },
                        {
                          onSuccess: () => {
                            setPath('')
                            setAdding(false)
                          },
                        },
                      )
                  }}
                >
                  <Tooltip content={MOUNT} className="min-w-0 flex-1">
                    <input
                      type="text"
                      value={path}
                      aria-label="The new folder, as the worker sees it"
                      placeholder="/music2"
                      spellCheck={false}
                      autoComplete="off"
                      autoFocus
                      onChange={(e) => setPath(e.target.value)}
                      className={`w-full font-mono ${fieldClass}`}
                    />
                  </Tooltip>
                  <Button type="submit" variant="primary" disabled={!fits || busy} busy={change.isPending}>
                    Add
                  </Button>
                </form>
              )
            )}
            {busy ? (
              <ScanProgress active={summary?.active} status={now?.scan_status} progress={now?.scan_progress} />
            ) : (
              folders.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-muted">
                    {now?.scan_status === 'failed' ? (
                      <span className="text-danger">The last reading stopped: {now.scan_error ?? 'unknown error'}</span>
                    ) : now?.scanned_at && now.tags_only ? (
                      <Help text="The first scan is a quick one: just the tracks’ tags, which the library is made from. Their covers, lyrics and the folders’ pictures are read by a re-scan, which starts once Get started is closed.">
                        {`Quick scan ${formatRelative(now.scanned_at)}.`}
                      </Help>
                    ) : now?.scanned_at ? (
                      `Scanned ${formatRelative(now.scanned_at)}.`
                    ) : (
                      'Not read yet.'
                    )}
                    {summary && summary.errors > 0 && (
                      <span className="text-danger">
                        {' '}
                        {formatCount(summary.errors)} {summary.errors === 1 ? 'file' : 'files'} couldn’t be read.
                      </span>
                    )}
                  </span>
                  <Button variant="primary" busy={read.isPending} onClick={() => read.mutate(null)}>
                    {folders.length > 1 ? 'Re-scan all' : 'Re-scan'}
                  </Button>
                </div>
              )
            )}
            {folders.length > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span id="own-scan-every">
                  <span className="block font-medium">
                    <Help text="A re-scan looks at every file, and reads the new and changed ones. Files added, taken out or renamed are picked up within a minute anyway, by the quick scans: a re-scan finds what they can’t, such as tags changed by another program. On a big library it takes hours, and keeps the disks busy: weekly is plenty for most. Only folders with quick scans and re-scans on.">
                      How often folders are re-scanned
                    </Help>
                  </span>
                  {!folders.some((f) => f.scan_auto) && (
                    <span className="block text-muted">
                      No folder has quick scans and re-scans on: turn them on in a folder’s settings.
                    </span>
                  )}
                </span>
                <Select
                  value={(now?.scan_every ?? 168) as 24 | 168 | 720}
                  options={EVERY}
                  onChange={(every) => change.mutate({ every })}
                  labelledBy="own-scan-every"
                  size="sm"
                  disabled={change.isPending || !folders.some((f) => f.scan_auto)}
                />
              </div>
            )}
            {now && now.tracks > 0 && (
              <CountTiles
                counts={[
                  ['Artists', now.artists],
                  ['Albums', now.albums],
                  ['Tracks', now.tracks],
                ]}
              />
            )}
            {read.isError && <Notice tone="error">{errorMessage(read.error)}</Notice>}
            {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
          </>
        )}
      </div>
      {settings && (
        <FolderDialog
          key={`${settings.id}-${settings.name}`}
          folder={settings}
          isFirst={folders[0]?.id === settings.id}
          busy={busy}
          onClose={() => setOpen(null)}
        />
      )}
      {confirm}
    </Card>
  )
}

/** How an artist's header picture and logo are picked where nobody here chose them. */
const PICK_AGAIN = 'M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5'
const SHUFFLE_EVERY: { value: NonNullable<Schemas['PicturePickIn']['every']>; label: string }[] = [
  { value: 'visit', label: 'Each visit' },
  { value: 'hour', label: 'Hourly' },
  { value: 'day', label: 'Daily' },
  { value: 'week', label: 'Weekly' },
  { value: 'month', label: 'Monthly' },
]
const PICTURE_PICKS: { value: NonNullable<Schemas['PicturePickIn']['pick']>; label: string }[] = [
  { value: 'popular', label: 'Most popular' },
  { value: 'random', label: 'Random popular' },
  { value: 'shuffle', label: 'Shuffle' },
]

/** Common → Library → Folders (admins, a library of Humpback's own): how large album covers
 * are kept, which of an artist's pictures comes first, and whether a chosen one is saved as
 * artist.jpg in the artist's folder. */
export function PicturesCard({ libraryId }: { libraryId: number }) {
  const library = useOwnLibrary(true)
  const set = useSetOwnSettings()
  const saving = useFolderSettings(libraryId)
  const setSaving = useSetFolderSettings(libraryId)
  const setPick = useSetPicturePick()
  const now = library.data
  const pick = now?.picture_pick ?? 'popular'
  const folder = now?.folder
  if (!folder) return null
  return (
    <Card title="Pictures">
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span id="own-cover-size">
            <span className="block font-medium">
              <Help text="Picking a smaller size will lead to Humpback decreasing the size of album covers larger than the chosen size.">
                Album artwork max size
              </Help>
            </span>
          </span>
          {/* (Changeable while the folder's read: the scan applies it once the files are read.) */}
          <Select
            value={(now.cover_px ?? 1000) as CoverPx}
            options={COVER_SIZES}
            onChange={(cover_px) => set.mutate({ cover_px })}
            labelledBy="own-cover-size"
            size="sm"
            disabled={set.isPending}
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span id="own-artist-pictures">
            <span className="block font-medium">
              <Help text="Which comes first when an artist has both an artist.jpg in the folder and a picture brought over from Plex.">
                Artists’ pictures
              </Help>
            </span>
          </span>
          <Select
            value={now.artist_pictures ?? 'folder'}
            options={ARTIST_PICTURES}
            onChange={(artist_pictures) => set.mutate({ artist_pictures })}
            labelledBy="own-artist-pictures"
            size="sm"
            disabled={set.isPending}
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span id="own-picture-pick">
            <span className="block font-medium">
              <Help text="For artists nobody here chose a header picture, logo or round picture for (a round picture only for artists with none of their own, in the files or made here). Most popular: the one chosen on most other servers, else (a header) fanart.tv’s most liked. Random popular: one of the five most popular, picked at random and kept until it’s picked again, here or in the artist’s editor. Shuffle: any of them, picked again as often as you choose (a round picture at most hourly).">
                Pictures not chosen here
              </Help>
            </span>
          </span>
          <div className="flex items-center gap-2">
            {pick !== 'popular' && (
              <Tooltip content="Pick again now, for every artist nobody here chose for">
                <button
                  type="button"
                  aria-label="Pick every picture again"
                  disabled={setPick.isPending}
                  onClick={() => setPick.mutate({ again: true })}
                  className={iconButton}
                >
                  <Icon d={PICK_AGAIN} />
                </button>
              </Tooltip>
            )}
            {pick === 'shuffle' && (
              <Select
                value={now.shuffle_every ?? 'day'}
                options={SHUFFLE_EVERY}
                onChange={(every) => setPick.mutate({ every })}
                label="How often shuffle picks again"
                size="sm"
                disabled={setPick.isPending}
              />
            )}
            <Select
              value={pick}
              options={PICTURE_PICKS}
              onChange={(chosen) => setPick.mutate({ pick: chosen })}
              labelledBy="own-picture-pick"
              size="sm"
              disabled={setPick.isPending}
            />
          </div>
        </div>
        <div className="flex items-start justify-between gap-4">
          <span id="own-artist-jpg">
            <span className="block font-medium">
              <Help text="A picture you pick for an artist is also saved as artist.jpg in the artist’s folder.">
                Save chosen pictures as artist.jpg
              </Help>
            </span>
          </span>
          <Switch
            on={Boolean(saving.data?.enabled)}
            labelledBy="own-artist-jpg"
            disabled={!saving.data || setSaving.isPending}
            onChange={(enabled) =>
              saving.data &&
              setSaving.mutate({
                enabled,
                plex_prefix: saving.data.plex_prefix ?? null,
                local_prefix: saving.data.local_prefix ?? null,
              })
            }
          />
        </div>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
        {setSaving.isError && <Notice tone="error">{errorMessage(setSaving.error)}</Notice>}
        {setPick.isError && <Notice tone="error">{errorMessage(setPick.error)}</Notice>}
      </div>
    </Card>
  )
}

/** Common → Library → Tools (admins, a library of Humpback's own): every artist's current
 * picture written into their folder as artist.jpg, and every chosen cover into its album's
 * folder as cover.jpg, each when asked. */
export function PicturesToDiskCard() {
  const library = useOwnLibrary(true)
  const write = useWriteArtistPictures()
  const writeCovers = useWriteAlbumCovers()
  const now = library.data
  if (!now?.folder) return null
  const last = (now.artist_jpg ?? {}) as { at?: string; requested_at?: string; written?: number; same?: number; skipped?: number }
  const writing = Boolean(last.requested_at && !last.at)
  const lastCovers = (now.cover_jpg ?? {}) as typeof last
  const writingCovers = Boolean(lastCovers.requested_at && !lastCovers.at)
  return (
    <Card title="Pictures to disk">
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <span className="min-w-0 flex-1">
            <span className="block font-medium">
              <Help text="Writes the picture each artist is shown with now into their folder as artist.jpg, where it isn’t that picture already. Read-only folders are left alone.">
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
                  Last time, {formatRelative(last.at)}: {formatCount(last.written ?? 0)} written, {formatCount(last.same ?? 0)} already
                  there, {formatCount(last.skipped ?? 0)} skipped.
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
              <Help text="Writes each cover you’ve picked for an album into the album’s folder as cover.jpg, so the folder and other players have it too. A cover.jpg that’s there already is replaced. Albums whose files aren’t in one folder, and read-only folders, are left alone.">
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
    </Card>
  )
}
