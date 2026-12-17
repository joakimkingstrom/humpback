import { useState } from 'react'
import { useFolderSettings, useSetFolderSettings } from '../api/artwork'
import { errorMessage, type Schemas } from '../api/client'
import { useFileErrors, useFilesSummary, useIgnoreFileErrors } from '../api/files'
import { useMusicFolder, useOwnLibrary, useReadOwnLibrary, useSetOwnSettings, useSetPicturePick } from '../api/hooks'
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

/** Once imported, Plex's pictures are kept here: Humpback's (the import names them Plex's). */
const KEPT_PICTURES = ARTIST_PICTURES.map((o) => (o.value === 'plex' ? { ...o, label: 'Humpback’s' } : o))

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

const ARRIVALS =
  'Files that arrive in this folder, from Lidarr for example, get the tags of their MusicBrainz release: titles, artists, numbers, MusicBrainz IDs, genres, and the folder’s cover if they have none. Humpback waits until nothing new has arrived for a few minutes. Then it asks Lidarr which release it downloaded, or goes by the release ID in the files, what they sound like, or a search. Only clear matches are written, as an edit you can undo. The rest wait for you in Edit → Tags. Needs changing files allowed.'

const EVERY: { value: 24 | 168 | 720; label: string }[] = [
  { value: 24, label: 'Daily' },
  { value: 168, label: 'Weekly' },
  { value: 720, label: 'Monthly' },
]

/** Which scans run for a folder by themselves, for its line in the list. */
const scansOf = (f: Folder) =>
  f.quick_auto && f.scan_auto ? ' · quick scans and re-scans' : f.quick_auto ? ' · quick scans' : f.scan_auto ? ' · re-scans' : ''

/** One folder's own settings, in a dialog: whether it has quick scans and re-scans, whether the
 * actions on import run for what's new in it, whether its files may be changed, and whether
 * what arrives in it is tagged by itself. */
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
          <span id="folder-quick-auto">
            <span className="block font-medium">
              <Help text="Every minute, Humpback checks which folders in here have changed (not the files), and scans those: files added, removed, or renamed are picked up within a minute. When off, changes here wait for a re-scan.">
                Quick scans
              </Help>
            </span>
          </span>
          <Switch
            on={Boolean(folder.quick_auto)}
            labelledBy="folder-quick-auto"
            disabled={change.isPending}
            onChange={(on) => change.mutate({ quick: folder.id, on })}
          />
        </div>
        <div className="flex items-start justify-between gap-4">
          <span id="folder-scan-auto">
            <span className="block font-medium">
              <Help text="Every file in here is checked as often as the library’s setting says. That finds what a quick scan can’t, such as tags changed by another app. On a big folder it takes hours and keeps the disks busy. When off, files are checked only when you choose Re-scan.">
                Re-scans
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
              <Help text="What you’ve chosen under Actions on import (logos, covers, lyrics) is done for artists and albums new in this folder, after each scan. When off, new music here is only scanned.">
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
              <Help text="Lets Humpback change the music files in this folder: edit tags, write a MusicBrainz release into them, rename or move them, and save pictures and lyrics beside them. Changes are made in the background after you’ve reviewed them, and every change is recorded and can be undone. When off, the folder is only scanned.">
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
        <div className={`flex items-start justify-between gap-4 ${folder.tag_editing ? '' : 'opacity-50'}`}>
          <span id="folder-tag-arrivals">
            <span className="block font-medium">
              <Help text={ARRIVALS}>Tag new arrivals</Help>
            </span>
          </span>
          <Switch
            on={folder.tag_editing && Boolean(folder.tag_arrivals)}
            labelledBy="folder-tag-arrivals"
            disabled={change.isPending || !folder.tag_editing}
            onChange={(on) => change.mutate({ arrivals: folder.id, on })}
          />
        </div>
        {!isFirst && (
          <div className="flex items-start justify-between gap-4">
            <span>
              <span className="block font-medium">
                <Help text="When two folders have the same track of the same release, the first folder’s file is the one played. The library is scanned again afterwards.">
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
  const [unscanned, setUnscanned] = useState(false)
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
  // The folder the scan under way is reading now.
  const active = summary?.active ?? (busy ? { status: now?.scan_status, progress: now?.scan_progress } : null)
  const reading = active?.status === 'running' ? (active.progress as { folder?: number } | undefined)?.folder : undefined
  return (
    <Card
      help="The library is scanned straight from the music folders’ tags. Everyone here plays from it, with their own ratings and scrobbles. Several folders make one library: an artist in two folders is one artist. When two folders have the same track of the same release, the earlier folder’s file plays."
      title="Folders"
      action={
        folders.length > 0 && (
          <Button size="sm" aria-expanded={adding} onClick={() => setAdding((on) => !on)}>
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
                        {scansOf(f)}
                        {folders.length > 1 && f.id === reading
                          ? ' · being scanned'
                          : folders.length > 1 && f.waiting
                            ? ' · waiting to be scanned'
                            : ''}
                        {folders.length > 1 && f.scanned_at ? ` · scanned ${formatRelative(f.scanned_at)}` : ''}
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
                        aria-label={`Scan ${f.path} again`}
                        disabled={busy || change.isPending}
                        onClick={() => change.mutate({ scan: f.id })}
                        className={iconButton}
                      >
                        <Icon d={READ_AGAIN} />
                      </button>
                    </Tooltip>
                    {folders.length > 1 && (
                      <Tooltip content="Remove this folder from the library">
                        <button
                          type="button"
                          aria-label={`Remove ${f.path} from the library`}
                          disabled={busy || change.isPending}
                          onClick={() =>
                            ask({
                              title: `Remove ${f.path} from the library?`,
                              body: 'The files stay where they are. The tracks are removed from the library, but their ratings and play counts are kept, and return if the folder is added again.',
                              yes: 'Remove',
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
                    Scan the folder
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
                  <Button type="submit" variant="primary" disabled={!fits} busy={change.isPending}>
                    Add
                  </Button>
                </form>
              )
            )}
            {busy ? (
              <ScanProgress
                active={summary?.active}
                status={now?.scan_status}
                progress={now?.scan_progress}
                folders={folders.length > 1 ? folders : undefined}
              />
            ) : (
              folders.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <span className="text-muted">
                    {now?.scan_status === 'failed' ? (
                      <span className="text-danger">The last scan stopped: {now.scan_error ?? 'unknown error'}</span>
                    ) : now?.scanned_at && now.tags_only ? (
                      <Help text="The first scan is quick: just the tracks’ tags, which the library is built from. Covers, lyrics, and folder pictures are scanned in a re-scan, which starts once Get started is closed.">
                        {`Quick scan ${formatRelative(now.scanned_at)}.`}
                      </Help>
                    ) : now?.scanned_at ? (
                      `Scanned ${formatRelative(now.scanned_at)}.`
                    ) : (
                      'Not scanned yet.'
                    )}
                    {summary && summary.errors > 0 && (
                      <>
                        {' '}
                        <Tooltip content="See which, and why">
                          <button
                            type="button"
                            onClick={() => setUnscanned(true)}
                            className="text-danger underline-offset-2 hover:underline"
                          >
                            {formatCount(summary.errors)} {summary.errors === 1 ? 'file' : 'files'} couldn’t be scanned.
                          </button>
                        </Tooltip>
                      </>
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
                    <Help text="A re-scan checks every file and scans the new and changed ones. Quick scans find files added, removed, or renamed within a minute. A re-scan finds what they can’t, such as tags changed by another app. On a big library it takes hours and keeps the disks busy, so weekly is plenty for most. Only for folders with re-scans on.">
                      How often folders are re-scanned
                    </Help>
                  </span>
                  {!folders.some((f) => f.scan_auto) && (
                    <span className="block text-muted">No folder has re-scans on: turn them on in a folder’s settings.</span>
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
      {unscanned && libraryId !== undefined && <UnscannedDialog libraryId={libraryId} onClose={() => setUnscanned(false)} />}
      {confirm}
    </Card>
  )
}

/** The files a scan couldn't read, and why: each can be ignored (not counted any more) until
 * it changes. */
function UnscannedDialog({ libraryId, onClose }: { libraryId: number; onClose: () => void }) {
  const found = useFileErrors(libraryId, true)
  const ignore = useIgnoreFileErrors(libraryId)
  const files = found.data?.files ?? []
  const count = found.data?.count ?? 0
  const empty = found.isSuccess && count === 0
  // (The last one ignored: nothing left to show.)
  const drop = (ids: number[] | null) => ignore.mutate(ids, { onSuccess: () => (ids === null || count <= ids.length) && onClose() })
  return (
    <Dialog
      title="Files that couldn’t be scanned"
      subtitle="Humpback couldn’t read these files’ tags, so they’re not in the library. Fix or replace a file and the next scan reads it again. An ignored file isn’t counted until it changes."
      onClose={onClose}
      actions={
        count > 1 && (
          <Button size="sm" busy={ignore.isPending && ignore.variables === null} disabled={ignore.isPending} onClick={() => drop(null)}>
            Ignore all
          </Button>
        )
      }
    >
      <div className="space-y-3 text-sm">
        {ignore.isError && <Notice tone="error">{errorMessage(ignore.error)}</Notice>}
        {found.isPending ? (
          <Spinner />
        ) : found.isError ? (
          <Notice tone="error">{errorMessage(found.error)}</Notice>
        ) : empty ? (
          <p className="text-muted">None any more.</p>
        ) : (
          <>
            {count > files.length && (
              <p className="text-muted">
                The first {formatCount(files.length)} of {formatCount(count)}.
              </p>
            )}
            <ul className="divide-y divide-border">
              {files.map((f) => (
                <li key={f.id} className="flex items-start justify-between gap-3 py-2.5">
                  <span className="min-w-0">
                    <span className="block break-all font-mono text-xs">{f.path}</span>
                    <span className="block text-xs text-muted">
                      {f.folder && `${f.folder} · `}
                      {f.error}
                    </span>
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`Ignore ${f.path}`}
                    busy={ignore.isPending && ignore.variables?.[0] === f.id}
                    disabled={ignore.isPending}
                    onClick={() => drop([f.id])}
                  >
                    Ignore
                  </Button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Dialog>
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
              <Help text="Album covers larger than the chosen size are resized to it.">Album artwork max size</Help>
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
              <Help text="Which picture is shown when an artist has both an artist.jpg in their folder and one kept in Humpback, such as one imported from Plex.">
                Artists’ pictures
              </Help>
            </span>
          </span>
          <Select
            value={now.artist_pictures ?? 'folder'}
            options={KEPT_PICTURES}
            onChange={(artist_pictures) => set.mutate({ artist_pictures })}
            labelledBy="own-artist-pictures"
            size="sm"
            disabled={set.isPending}
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span id="own-picture-pick">
            <span className="block font-medium">
              <Help text="For artists nobody chose a header picture, logo, or round picture for (round pictures only for artists without their own). Most popular: the one chosen on most other servers, else fanart.tv’s most liked. Random popular: one of the five most popular, kept until chosen again. Shuffle: any of them, chosen again as often as you set (round pictures at most hourly).">
                Pictures from other Humpbacks
              </Help>
            </span>
          </span>
          <div className="flex items-center gap-2">
            {pick !== 'popular' && (
              <Tooltip content="Choose again now, for every artist without a chosen picture">
                <button
                  type="button"
                  aria-label="Choose every picture again"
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
                label="How often to shuffle"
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
              <Help text="Pictures you choose for an artist are also saved as artist.jpg in the artist’s folder.">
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
