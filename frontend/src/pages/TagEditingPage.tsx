import { useDeferredValue, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { errorMessage } from '../api/client'
import {
  bulk,
  DEFAULT_TEMPLATE,
  SKIPPED_DAYS,
  useAlbumIssues,
  useFilesSummary,
  useRefreshFiles,
  type AlbumIssue,
  type AlbumIssues,
  type MbBest,
  type RenamePlan,
} from '../api/files'
import { folderKey, type EditorFolder } from '../api/editor'
import { ArrivalsCard } from '../components/ArrivalsCard'
import { ChosenTags } from '../components/EditTagsDialog'
import { CoverTagsDialog } from '../components/CoverTags'
import { MenuButton, type MenuItem } from '../components/Menu'
import { PicturesToDiskDialog } from '../components/PicturesToDisk'
import { TagHistory } from '../components/TagEditor'
import { useMe } from '../api/hooks'
import { Dialog } from '../components/Dialog'
import { FolderTree } from '../components/FolderTree'
import { Segmented } from '../components/Segmented'
import { DuplicatesDialog } from '../components/DuplicatesDialog'
import { SoundQualityDialog } from '../components/SoundQualityDialog'
import { LyricsDialog } from '../components/LyricsDialog'
import { Artwork } from '../components/library'
import { Select } from '../components/Select'
import { UnknownFilesCard } from './SettingsPage'
import { Tooltip } from '../components/Tooltip'
import { Badge, Button, Notice, Spinner } from '../components/ui'
import { fieldClass, fieldFrame } from '../components/looks'
import { useLibrary } from '../components/useLibrary'
import { formatCount, formatRelative } from '../format'
import { storedTemplate, storeTemplate } from '../renameTemplate'

const PAGE = 50

const ISSUES: { value: AlbumIssue; label: string }[] = [
  { value: 'any', label: 'All issues' },
  { value: 'differs', label: 'Differs from the library' },
  { value: 'no_mbid', label: 'No MusicBrainz ID' },
  { value: 'missing', label: 'Missing tags' },
  { value: 'errors', label: 'Unreadable files' },
  { value: 'all', label: 'Every album' },
]

/** Plex's fields as the list names them. */
const FIELD_NAMES: Record<string, string> = {
  title: 'title',
  artist: 'artist',
  album: 'album',
  albumartist: 'album artist',
  track: 'track',
  disc: 'disc',
  year: 'year',
  genre: 'genre',
}

type Action = 'musicbrainz' | 'rename' | 'lyrics' | 'duplicates' | 'quality' | 'pictures' | 'covers'

/** Library → Edit → Tags (server owners): the files' tags, chosen by album or folder and
 * edited; its History (/library/edit/tags/history) and the unknown files
 * (/library/edit/tags/unknown) beside it, and the Tools for the whole library in a menu. */
export function TagEditingPage() {
  const { active, blocker } = useLibrary()
  const path = useLocation().pathname.replace(/\/$/, '')
  if (blocker) return blocker
  if (!active!.is_owner) return <Notice>Only the server’s owner can edit the files’ tags.</Notice>
  if (path.endsWith('/history')) return <TagEditingHistory libraryId={active!.id} />
  if (path.endsWith('/unknown')) return <TagEditingUnknown libraryId={active!.id} />
  return <TagEditing libraryId={active!.id} />
}

function TagEditing({ libraryId }: { libraryId: number }) {
  const summary = useFilesSummary(libraryId)
  const [issue, setIssue] = useState<AlbumIssue>('any')
  const [query, setQuery] = useState('')
  const q = useDeferredValue(query.trim())
  const [offset, setOffset] = useState(0)
  const [hideSkipped, setHideSkipped] = useHideSkipped()
  const skippedWithin = hideSkipped ? SKIPPED_DAYS : 0
  const page = useAlbumIssues(libraryId, issue, q, offset, PAGE, skippedWithin)
  const refreshList = useRefreshFiles(libraryId)
  const [selected, setSelected] = useState<Map<number, AlbumIssues>>(new Map())
  const [view, setView] = useState<'albums' | 'folders'>('albums')
  const [folders, setFolders] = useState<Map<string, EditorFolder>>(new Map())
  const chooseFolder = (folder: EditorFolder, add: boolean) =>
    setFolders((f) => {
      const key = folderKey(folder)
      if (!add) return f.size === 1 && f.has(key) ? new Map() : new Map([[key, folder]])
      const next = new Map(f)
      if (next.has(key)) next.delete(key)
      else next.set(key, folder)
      return next
    })
  const [action, setAction] = useState<Action | null>(null)
  const [batch, setBatch] = useState(0) // a new MusicBrainz dialog for the next albums
  // Albums offered in MusicBrainz dialogs here: the next batch is albums not offered yet.
  const offered = useRef<Set<number>>(new Set())
  // Albums fixed here: hidden from the list while the worker writes their files (the list
  // only catches up once they've been read again).
  const [written, setWritten] = useState<Set<number>>(new Set())
  const onWritten = (key: number) => setWritten((w) => new Set(w).add(key))
  /** The next PAGE albums with this filter and search that haven't been offered or fixed
   * yet, selected, in a new MusicBrainz dialog. */
  const nextBatch = async () => {
    const next: AlbumIssues[] = []
    for (let from = 0; next.length < PAGE; from += 200) {
      const found = await bulk.albumIssues(libraryId, issue, q, from, 200, skippedWithin)
      for (const a of found.items) {
        if (next.length < PAGE && !written.has(a.item_key) && !offered.current.has(a.item_key)) next.push(a)
      }
      if (from + 200 >= found.total) break
    }
    if (next.length) {
      setSelected(new Map(next.map((a) => [a.item_key, a])))
      setBatch((b) => b + 1)
    }
    return next.length
  }
  // Closing a dialog lets go of the albums it fixed (not before: its rows stay put).
  const closeAction = () => {
    setSelected((s) => new Map([...s].filter(([key]) => !written.has(key))))
    setAction(null)
  }

  if (summary.isPending) return <Spinner />
  if (summary.isError) return <Notice tone="error">{errorMessage(summary.error)}</Notice>
  if (!summary.data.mapped || summary.data.files === 0)
    return (
      <Notice>
        Humpback needs to scan the files first: map the music folder and scan it on{' '}
        <Link to="/settings/common/library/folders" className="text-accent hover:underline">
          Settings → Library
        </Link>
        .
      </Notice>
    )
  const canWrite = summary.data.tag_editing
  const all = page.data?.items ?? []
  const items = issue === 'all' ? all : all.filter((a) => !written.has(a.item_key))
  const hiddenHere = all.length - items.length
  const counts = page.data?.counts ?? {}
  const toggle = (a: AlbumIssues) =>
    setSelected((s) => {
      const next = new Map(s)
      if (next.has(a.item_key)) next.delete(a.item_key)
      else next.set(a.item_key, a)
      return next
    })
  const allOnPage = items.length > 0 && items.every((a) => selected.has(a.item_key))
  const togglePage = () =>
    setSelected((s) => {
      const next = new Map(s)
      for (const a of items) {
        if (allOnPage) next.delete(a.item_key)
        else next.set(a.item_key, a)
      }
      return next
    })
  const chosen = [...selected.values()]

  return (
    <div className="space-y-4">
      <Top tab="tags" onTool={setAction} />
      {!canWrite && (
        <Notice tone="warn">
          Writing to the files is off, so you can look but not fix. Turn on tag editing on{' '}
          <Link to="/settings/common/library/folders" className="underline">
            Settings → Library → Folders
          </Link>
          .
        </Notice>
      )}
      <ArrivalsCard libraryId={libraryId} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(20rem,26rem)_1fr]">
        <div className="min-w-0 space-y-4">
          <Segmented
            label="Choose by"
            value={view}
            onChange={setView}
            options={[
              ['albums', 'Albums'],
              ['folders', 'Folders'],
            ]}
          />
          {view === 'folders' ? (
            <FolderTree libraryId={libraryId} chosen={new Set(folders.keys())} onChoose={chooseFolder} />
          ) : (
            <>
              <div className="flex flex-wrap gap-2">
                <Select
                  label="Show"
                  value={issue}
                  onChange={(v) => {
                    setIssue(v)
                    setOffset(0)
                  }}
                  options={ISSUES.map((o) => ({
                    value: o.value,
                    label:
                      o.value === 'all'
                        ? `${o.label} (${formatCount(page.data?.albums ?? 0)})`
                        : `${o.label} (${formatCount(counts[o.value] ?? 0)})`,
                  }))}
                />
                <input
                  type="search"
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value)
                    setOffset(0)
                  }}
                  placeholder="Search albums and artists"
                  aria-label="Search albums and artists"
                  className={`min-w-0 flex-1 basis-56 ${fieldClass}`}
                />
              </div>
              <label className="flex items-center gap-2 text-sm text-muted">
                <input
                  type="checkbox"
                  checked={hideSkipped}
                  onChange={(e) => {
                    setHideSkipped(e.target.checked)
                    setOffset(0)
                  }}
                />
                Hide albums skipped in the last {SKIPPED_DAYS} days
                {hideSkipped && (page.data?.skipped_hidden ?? 0) > 0 && ` (${formatCount(page.data!.skipped_hidden)} hidden)`}
              </label>
              {(page.data?.not_in_plex ?? 0) > 0 && (
                <p className="text-xs text-muted">
                  {formatCount(page.data!.not_in_plex)} {page.data!.not_in_plex === 1 ? 'file isn’t' : 'files aren’t'} in the library at
                  all: identify them by sound under{' '}
                  <Link to="/library/edit/tags/unknown" className="text-accent hover:underline">
                    Unknown files
                  </Link>
                  .
                </p>
              )}

              {page.isPending ? (
                <Spinner />
              ) : page.isError ? (
                <Notice tone="error">{errorMessage(page.error)}</Notice>
              ) : items.length === 0 ? (
                <p className="text-sm text-muted">
                  {hiddenHere > 0
                    ? 'Every album on this page has been fixed.'
                    : issue === 'any' && !q
                      ? 'Every album looks fine.'
                      : 'No albums match.'}
                </p>
              ) : (
                <>
                  <div className="flex items-center justify-between gap-3 text-xs text-muted">
                    <label className="flex items-center gap-2">
                      <input type="checkbox" checked={allOnPage} onChange={togglePage} />
                      Choose all on this page
                    </label>
                    <span>
                      {hiddenHere > 0 && `${formatCount(hiddenHere)} just fixed, hidden · `}
                      {formatCount(offset + 1)}–{formatCount(offset + all.length)} of {formatCount(page.data.total)}
                    </span>
                  </div>
                  <ul className="divide-y divide-border rounded-xl border border-border bg-surface">
                    {items.map((a) => (
                      <AlbumRow
                        key={a.item_key}
                        libraryId={libraryId}
                        album={a}
                        checked={selected.has(a.item_key)}
                        onToggle={() => toggle(a)}
                        onUnskip={async () => {
                          await bulk.unskipAlbum(libraryId, a.item_key)
                          await refreshList()
                        }}
                      />
                    ))}
                  </ul>
                  {page.data.total > PAGE && (
                    <div className="flex justify-center gap-2">
                      <Button variant="ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                        Previous
                      </Button>
                      <Button variant="ghost" disabled={offset + PAGE >= page.data.total} onClick={() => setOffset(offset + PAGE)}>
                        Next
                      </Button>
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
        <section aria-label="Tags" className="min-w-0 rounded-xl border border-border bg-surface p-4">
          <ChosenTags
            libraryId={libraryId}
            canWrite={canWrite}
            selection={
              view === 'folders'
                ? folders.size
                  ? { folders: [...folders.values()].map((f) => ({ folder_id: f.folder_id, path: f.path, deep: true })) }
                  : null
                : chosen.length
                  ? { album_keys: chosen.map((a) => a.item_key) }
                  : null
            }
          />
        </section>
      </div>

      {view === 'albums' && chosen.length > 0 && (
        // (Floats at the foot of the screen, above the now-playing bar when it's there.)
        <div className="sticky bottom-20 z-20 flex flex-wrap items-center gap-2 rounded-xl border border-border glass bg-surface p-3 shadow-lg md:bottom-[calc(1rem+var(--np-bottom,0px))]">
          <span className="mr-auto text-sm font-medium">
            {formatCount(chosen.length)} {chosen.length === 1 ? 'album' : 'albums'} selected
          </span>
          <Button variant="primary" onClick={() => setAction('musicbrainz')}>
            Look up on MusicBrainz
          </Button>
          <Button onClick={() => setAction('rename')}>Rename files</Button>
          <Button onClick={() => setAction('lyrics')}>Lyrics</Button>
          <Button variant="ghost" onClick={() => setSelected(new Map())}>
            Clear
          </Button>
        </div>
      )}
      {action === 'musicbrainz' && (
        <BulkMusicBrainz
          key={batch}
          libraryId={libraryId}
          albums={chosen}
          canWrite={canWrite}
          onWritten={onWritten}
          onOffered={(keys) => keys.forEach((k) => offered.current.add(k))}
          onNext={nextBatch}
          onClose={closeAction}
        />
      )}
      {action === 'rename' && <BulkRename libraryId={libraryId} albums={chosen} canWrite={canWrite} onClose={() => setAction(null)} />}
      {action === 'lyrics' && (
        <LyricsDialog libraryId={libraryId} albums={chosen.map((a) => a.item_key)} canWrite={canWrite} onClose={() => setAction(null)} />
      )}
      {action === 'quality' && <SoundQualityDialog libraryId={libraryId} onClose={() => setAction(null)} />}
      {action === 'duplicates' && <DuplicatesDialog libraryId={libraryId} canWrite={canWrite} onClose={() => setAction(null)} />}
      {action === 'pictures' && <PicturesToDiskDialog onClose={() => setAction(null)} />}
      {action === 'covers' && <CoverTagsDialog libraryId={libraryId} canWrite={canWrite} onClose={() => setAction(null)} />}
    </div>
  )
}

type Tool = 'duplicates' | 'quality' | 'pictures' | 'covers'

type Tab = 'tags' | 'history' | 'unknown'
const TAB_PATH: Record<Tab, string> = {
  tags: '/library/edit/tags',
  history: '/library/edit/tags/history',
  unknown: '/library/edit/tags/unknown',
}

/** Above the editor, its history, and the unknown files: which of them, and the Tools for the
 * whole library. */
function Top({ tab, onTool }: { tab: Tab; onTool: (tool: Tool) => void }) {
  const navigate = useNavigate()
  const admin = Boolean(useMe().data?.is_admin)
  const tools: MenuItem[] = [
    { label: 'Lyrics for the whole library', to: '/library/edit/lyrics' },
    { label: 'Duplicate files', onSelect: () => onTool('duplicates') },
    { label: 'Sound quality (beta)', onSelect: () => onTool('quality') },
    { label: 'Original artists of covers', onSelect: () => onTool('covers') },
    ...(admin ? [{ label: 'Pictures to disk', onSelect: () => onTool('pictures') }] : []),
  ]
  return (
    <div className="flex flex-wrap items-center justify-between gap-2">
      <Segmented
        label="Show"
        value={tab}
        onChange={(t) => navigate(TAB_PATH[t])}
        options={[
          ['tags', 'Editor'],
          ['history', 'History'],
          ['unknown', 'Unknown files'],
        ]}
        tips={{
          history: 'Everything written to the files, newest first: each edit can be undone, as a whole or change by change.',
          unknown:
            'Files the library can’t place, missing their tags: identify them by their sound (AcoustID and MusicBrainz), then write their tags.',
        }}
      />
      <MenuButton label="Tools" items={tools} />
    </div>
  )
}

/** Library → Edit → Tags → History: every edit written to the files. */
function TagEditingHistory({ libraryId }: { libraryId: number }) {
  const [action, setAction] = useState<Tool | null>(null)
  const summary = useFilesSummary(libraryId)
  const canWrite = Boolean(summary.data?.tag_editing)
  return (
    <div className="space-y-4">
      <Top tab="history" onTool={setAction} />
      <TagHistory libraryId={libraryId} empty />
      {action === 'quality' && <SoundQualityDialog libraryId={libraryId} onClose={() => setAction(null)} />}
      {action === 'duplicates' && <DuplicatesDialog libraryId={libraryId} canWrite={canWrite} onClose={() => setAction(null)} />}
      {action === 'pictures' && <PicturesToDiskDialog onClose={() => setAction(null)} />}
      {action === 'covers' && <CoverTagsDialog libraryId={libraryId} canWrite={canWrite} onClose={() => setAction(null)} />}
    </div>
  )
}

/** Library → Edit → Tags → Unknown files: files the library can't place, identified by sound. */
function TagEditingUnknown({ libraryId }: { libraryId: number }) {
  const [action, setAction] = useState<Tool | null>(null)
  const summary = useFilesSummary(libraryId)
  const canWrite = Boolean(summary.data?.tag_editing)
  return (
    <div className="space-y-4">
      <Top tab="unknown" onTool={setAction} />
      <UnknownFilesCard libraryId={libraryId} />
      {summary.data && (!summary.data.mapped || !summary.data.files) && (
        <p className="text-sm text-muted">No files have been read yet: the music folder is set on Settings → Library → Folders.</p>
      )}
      {action === 'quality' && <SoundQualityDialog libraryId={libraryId} onClose={() => setAction(null)} />}
      {action === 'duplicates' && <DuplicatesDialog libraryId={libraryId} canWrite={canWrite} onClose={() => setAction(null)} />}
      {action === 'pictures' && <PicturesToDiskDialog onClose={() => setAction(null)} />}
      {action === 'covers' && <CoverTagsDialog libraryId={libraryId} canWrite={canWrite} onClose={() => setAction(null)} />}
    </div>
  )
}

function AlbumRow({
  libraryId,
  album: a,
  checked,
  onToggle,
  onUnskip,
}: {
  libraryId: number
  album: AlbumIssues
  checked: boolean
  onToggle: () => void
  onUnskip: () => Promise<void>
}) {
  const [unskipping, setUnskipping] = useState(false)
  const badges: string[] = []
  if (a.errors) badges.push(`${formatCount(a.errors)} unreadable`)
  if (a.missing) badges.push(`${formatCount(a.missing)} ${a.missing === 1 ? 'file' : 'files'} missing tags`)
  if (a.differs)
    badges.push(
      `${a.differs === a.files ? 'Differs' : a.differs === 1 ? '1 file differs' : `${formatCount(a.differs)} files differ`} from the library: ${a.differing_fields.map((f) => FIELD_NAMES[f] ?? f).join(', ')}`,
    )
  if (a.no_mbid) badges.push(a.no_mbid === a.files ? 'No MusicBrainz ID' : `${formatCount(a.no_mbid)} without MusicBrainz ID`)
  return (
    <li className="flex items-center gap-3 px-3 py-2">
      <input type="checkbox" checked={checked} onChange={onToggle} aria-label={`Choose ${a.title}`} className="shrink-0" />
      <Artwork libraryId={libraryId} path={a.thumb} title={a.title} size={64} className="size-12 shrink-0" />
      <div className="min-w-0 flex-1">
        <Link to={`/library/albums/${a.item_key}`} className="block truncate text-sm font-medium hover:underline">
          {a.title}
        </Link>
        <p className="truncate text-xs text-muted">
          {[a.artist_title, a.year, `${formatCount(a.files)} ${a.files === 1 ? 'file' : 'files'}`].filter(Boolean).join(' · ')}
        </p>
        {badges.length > 0 && (
          <div className="mt-1 flex flex-wrap gap-1">
            {badges.map((b) => (
              <Badge key={b}>{b}</Badge>
            ))}
          </div>
        )}
      </div>
      {a.skipped_at && (
        <span className="flex shrink-0 items-center gap-1 text-xs text-muted">
          Skipped {formatRelative(a.skipped_at)}
          <Tooltip content="Don’t skip it any more">
            <Button
              variant="ghost"
              size="xs"
              busy={unskipping}
              aria-label={`Stop skipping ${a.title}`}
              onClick={async () => {
                setUnskipping(true)
                try {
                  await onUnskip()
                } finally {
                  setUnskipping(false)
                }
              }}
            >
              <svg viewBox="0 0 16 16" className="size-4" aria-hidden>
                <path
                  d="M3.5 6.5h6.5a3 3 0 0 1 0 6H6.5M3.5 6.5l3-3M3.5 6.5l3 3"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </Button>
          </Tooltip>
        </span>
      )}
    </li>
  )
}

/** Runs `work` for each album in turn when the dialog opens (and stops when it closes). */
const HIDE_SKIPPED_KEY = 'tag-editing-hide-skipped'

/** Whether albums skipped lately are left out (on unless turned off; remembered here). */
function useHideSkipped(): [boolean, (hide: boolean) => void] {
  const [hide, setHide] = useState(() => {
    try {
      return localStorage.getItem(HIDE_SKIPPED_KEY) !== 'off'
    } catch {
      return true
    }
  })
  const change = (next: boolean) => {
    setHide(next)
    try {
      localStorage.setItem(HIDE_SKIPPED_KEY, next ? 'on' : 'off')
    } catch {
      // private browsing: just for now
    }
  }
  return [hide, change]
}

function useEach<T>(albums: AlbumIssues[], work: (album: AlbumIssues) => Promise<T>, start = true) {
  const [results, setResults] = useState<Record<number, { busy?: boolean; value?: T; error?: string }>>({})
  const set = (key: number, patch: { busy?: boolean; value?: T; error?: string }) => setResults((r) => ({ ...r, [key]: patch }))
  const run = useRef(0)
  const go = () => {
    const id = ++run.current
    setResults({})
    void (async () => {
      for (const album of albums) {
        if (run.current !== id) return
        set(album.item_key, { busy: true })
        try {
          const value = await work(album)
          if (run.current !== id) return
          set(album.item_key, { value })
        } catch (e) {
          if (run.current !== id) return
          set(album.item_key, { error: errorMessage(e) })
        }
      }
    })()
  }
  useEffect(() => {
    if (start) go()
    const runs = run // the counter itself (not a DOM node): bumping it stops a run
    return () => {
      runs.current++
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when the dialog opens
  }, [])
  return { results, go }
}

/** What happened to each album when its edit was written. */
function useWrites(onWritten?: (key: number) => void) {
  const [writes, setWrites] = useState<Record<number, 'writing' | 'written' | string>>({})
  const write = async (key: number, request: () => Promise<unknown>) => {
    setWrites((w) => ({ ...w, [key]: 'writing' }))
    try {
      await request()
      setWrites((w) => ({ ...w, [key]: 'written' }))
      onWritten?.(key)
    } catch (e) {
      setWrites((w) => ({ ...w, [key]: errorMessage(e) }))
    }
  }
  return { writes, write }
}

function WriteState({ state }: { state: 'writing' | 'written' | string | undefined }) {
  if (state === undefined) return null
  if (state === 'writing') return <Spinner small />
  if (state === 'written') return <Badge tone="ok">Queued for writing</Badge>
  return <span className="text-xs text-danger">{state}</span>
}

function BulkMusicBrainz({
  libraryId,
  albums,
  canWrite,
  onWritten,
  onOffered,
  onNext,
  onClose,
}: {
  libraryId: number
  albums: AlbumIssues[]
  canWrite: boolean
  onWritten?: (key: number) => void
  onOffered?: (keys: number[]) => void
  /** Open the dialog on the next albums (resolves to how many). */
  onNext?: () => Promise<number>
  onClose: () => void
}) {
  useEffect(() => {
    onOffered?.(albums.map((a) => a.item_key))
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the albums it opened with
  }, [])
  const [acceptedAll, setAcceptedAll] = useState(0)
  const [loadingNext, setLoadingNext] = useState(false)
  const [noMore, setNoMore] = useState(false)
  const { results } = useEach<MbBest>(albums, (a) => bulk.best(libraryId, a.item_key))
  const { writes, write } = useWrites(onWritten)
  const [skipped, setSkipped] = useState<Set<number>>(new Set())
  const [skippedRest, setSkippedRest] = useState(0)
  // Skipped albums are remembered, so the list can leave them out for a while.
  const skip = (keys: number[]) => {
    setSkipped((s) => new Set([...s, ...keys]))
    void bulk.skipAlbums(libraryId, keys).catch(() => {})
  }
  const refresh = useRefreshFiles(libraryId)
  const accept = (a: AlbumIssues, best: MbBest) => write(a.item_key, () => bulk.applyRelease(libraryId, a.item_key, best.release!.id))
  const clear = albums.filter((a) => {
    const best = results[a.item_key]?.value
    return best?.clear && best.changes > 0 && !writes[a.item_key] && !skipped.has(a.item_key)
  })
  const looking = albums.some((a) => !results[a.item_key] || results[a.item_key].busy)
  const [acceptingAll, setAcceptingAll] = useState(false)
  // Not accepted (or written) and not skipped yet.
  const rest = albums.filter((a) => !writes[a.item_key] && !skipped.has(a.item_key))

  return (
    <Dialog
      title="MusicBrainz releases"
      subtitle="The most likely release for each album: from the release ID already in its files, from identifying the tracks by sound, or by searching. Clear matches (every file matched, the same number of tracks, a near-certain find) can be accepted together."
      onClose={() => {
        void refresh()
        onClose()
      }}
    >
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            disabled={!canWrite || clear.length === 0}
            busy={acceptingAll}
            onClick={async () => {
              setAcceptingAll(true)
              for (const a of clear) await accept(a, results[a.item_key]!.value!)
              setAcceptingAll(false)
              setAcceptedAll(clear.length)
            }}
          >
            Accept {clear.length || ''} clear {clear.length === 1 ? 'match' : 'matches'}
          </Button>
          {!looking && rest.length > 0 && (
            <Tooltip content={`Leave them for now: hidden from the list for ${SKIPPED_DAYS} days`}>
              <Button
                variant="ghost"
                onClick={() => {
                  skip(rest.map((a) => a.item_key))
                  setSkippedRest(rest.length)
                }}
              >
                Skip the rest ({formatCount(rest.length)})
              </Button>
            </Tooltip>
          )}
          {looking && (
            <span className="flex items-center gap-2 text-xs text-muted">
              <Spinner small /> Looking them up, one a second (MusicBrainz’s limit)…
            </span>
          )}
        </div>
        {(acceptedAll > 0 || skippedRest > 0) && onNext && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg bg-ok/10 px-3 py-2">
            <span className="mr-auto">
              {[
                acceptedAll > 0 && `${formatCount(acceptedAll)} ${acceptedAll === 1 ? 'album' : 'albums'} queued for writing.`,
                skippedRest > 0 && `${formatCount(skippedRest)} skipped.`,
              ]
                .filter(Boolean)
                .join(' ')}
              {noMore && ' There are no more albums to look at here.'}
            </span>
            {!noMore && (
              <Button
                size="sm"
                busy={loadingNext}
                onClick={async () => {
                  setLoadingNext(true)
                  try {
                    if ((await onNext()) === 0) setNoMore(true)
                  } finally {
                    setLoadingNext(false)
                  }
                }}
              >
                Next {PAGE} albums
              </Button>
            )}
          </div>
        )}
        <ul className="max-h-[60dvh] divide-y divide-border overflow-y-auto">
          {albums.map((a) => {
            const r = results[a.item_key]
            const best = r?.value
            const rel = best?.release
            return (
              <li key={a.item_key} className="space-y-1 py-2.5">
                <div className="flex items-center justify-between gap-2">
                  <Link to={`/library/albums/${a.item_key}`} className="min-w-0 truncate font-medium hover:underline">
                    <span className="font-normal text-muted">{a.artist_title} ·</span> {a.title}
                  </Link>
                  <WriteState state={writes[a.item_key]} />
                </div>
                {!r || r.busy ? (
                  <p className="text-xs text-muted">{r?.busy ? 'Looking…' : 'Waiting…'}</p>
                ) : r.error ? (
                  <p className="text-xs text-danger">{r.error}</p>
                ) : !rel ? (
                  <p className="text-xs text-muted">{best?.note ?? 'Nothing found.'}</p>
                ) : (
                  <>
                    <p className="text-xs">
                      <a
                        href={`https://musicbrainz.org/release/${rel.id}`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-accent hover:underline"
                      >
                        {rel.title}
                      </a>{' '}
                      by {rel.artist} · {[rel.date?.slice(0, 4), rel.country, rel.formats, rel.label].filter(Boolean).join(', ')}
                    </p>
                    <p className="text-xs text-muted">
                      {best.source === 'tags'
                        ? 'The release ID in the files'
                        : best.source === 'sound'
                          ? `Identified by sound (${rel.score}% of the files)`
                          : `Search score ${rel.score}`}
                      {' · '}
                      {best.matched} of {best.files} files matched · {best.changes} {best.changes === 1 ? 'change' : 'changes'}
                    </p>
                    <div className="flex flex-wrap items-center gap-2">
                      {best.changes === 0 ? (
                        <Badge tone="ok">The files already match</Badge>
                      ) : best.clear ? (
                        <Badge tone="ok">Clear match</Badge>
                      ) : (
                        <span className="text-xs text-warn">{best.note}</span>
                      )}
                      {best.changes > 0 && !writes[a.item_key] && !skipped.has(a.item_key) && (
                        <>
                          <Button variant="secondary" size="sm" disabled={!canWrite} onClick={() => void accept(a, best)}>
                            Accept
                          </Button>
                          <Button variant="ghost" size="sm" onClick={() => skip([a.item_key])}>
                            Skip
                          </Button>
                        </>
                      )}
                      {skipped.has(a.item_key) && <span className="text-xs text-muted">Skipped</span>}
                      <Link to={`/library/albums/${a.item_key}`} className="text-xs text-muted hover:text-text">
                        Choose another on the album page →
                      </Link>
                    </div>
                  </>
                )}
              </li>
            )
          })}
        </ul>
      </div>
    </Dialog>
  )
}

async function waitForPlan(libraryId: number, jobId: number, stopped: () => boolean): Promise<RenamePlan> {
  for (;;) {
    const plan = await bulk.renamePlan(libraryId, jobId)
    if (plan.job.status === 'succeeded' || plan.job.status === 'failed' || stopped()) return plan
    await new Promise((resolve) => setTimeout(resolve, 1000))
  }
}

function BulkRename({
  libraryId,
  albums,
  canWrite,
  onClose,
}: {
  libraryId: number
  albums: AlbumIssues[]
  canWrite: boolean
  onClose: () => void
}) {
  const [template, setTemplate] = useState(storedTemplate)
  const closed = useRef(false)
  useEffect(
    () => () => {
      closed.current = true
    },
    [],
  )
  const { results, go } = useEach(
    albums,
    async (a) => {
      const job = await bulk.planRenames(libraryId, a.item_key, template.trim())
      return waitForPlan(libraryId, job.id, () => closed.current)
    },
    false,
  )
  const { writes, write } = useWrites()
  const refresh = useRefreshFiles(libraryId)
  const [moving, setMoving] = useState(false)
  const checked = Object.keys(results).length > 0
  const looking = checked && albums.some((a) => !results[a.item_key] || results[a.item_key].busy)
  const todo = albums.filter((a) => {
    const plan = results[a.item_key]?.value
    return plan?.job.status === 'succeeded' && plan.moves.length > 0 && !writes[a.item_key]
  })

  const check = (e: FormEvent) => {
    e.preventDefault()
    storeTemplate(template.trim())
    go()
  }

  return (
    <Dialog
      title="Rename the albums' files"
      subtitle="Into folders and names from a template (the same one as on album pages). Nothing moves until you've seen where everything goes; each album's moves are their own edit, undone from its page."
      onClose={() => {
        void refresh()
        onClose()
      }}
    >
      <div className="space-y-3 text-sm">
        <form onSubmit={check} className="flex flex-wrap gap-2">
          <input
            value={template}
            onChange={(e) => setTemplate(e.target.value)}
            aria-label="Template"
            spellCheck={false}
            autoComplete="off"
            className={`min-w-0 flex-1 basis-72 ${fieldFrame} px-3 py-2 font-mono text-sm`}
          />
          <Button type="submit" variant="secondary" busy={looking} disabled={!template.trim()}>
            Check where everything goes
          </Button>
          {template !== DEFAULT_TEMPLATE && (
            <Button variant="ghost" onClick={() => setTemplate(DEFAULT_TEMPLATE)}>
              The usual layout
            </Button>
          )}
        </form>
        {checked && (
          <>
            <Button
              variant="primary"
              disabled={!canWrite || todo.length === 0 || looking}
              busy={moving}
              onClick={async () => {
                setMoving(true)
                for (const a of todo) await write(a.item_key, () => bulk.applyRenames(libraryId, results[a.item_key]!.value!.job.id))
                setMoving(false)
              }}
            >
              Move the files of {todo.length || ''} {todo.length === 1 ? 'album' : 'albums'}
            </Button>
            <ul className="max-h-[55dvh] divide-y divide-border overflow-y-auto">
              {albums.map((a) => {
                const r = results[a.item_key]
                const plan = r?.value
                return (
                  <li key={a.item_key} className="space-y-1 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <p className="min-w-0 truncate font-medium">
                        <span className="font-normal text-muted">{a.artist_title} ·</span> {a.title}
                      </p>
                      <WriteState state={writes[a.item_key]} />
                    </div>
                    <p className="text-xs text-muted">
                      {!r || r.busy
                        ? 'Working out the moves…'
                        : r.error
                          ? r.error
                          : plan!.job.status === 'failed'
                            ? plan!.job.error
                            : plan!.moves.length === 0
                              ? 'Already where the template puts them.'
                              : `${plan!.moves.length} to move${plan!.skipped.length ? `, ${plan!.skipped.length} can't` : ''}`}
                    </p>
                    {plan && plan.moves.length > 0 && (
                      <details className="text-xs">
                        <summary className="cursor-pointer text-muted hover:text-text">Where they go</summary>
                        <ul className="mt-1 space-y-0.5 font-mono">
                          {plan.moves.slice(0, 30).map((m) => (
                            <li key={m.source} className="break-all">
                              {m.target}
                            </li>
                          ))}
                          {plan.moves.length > 30 && <li className="text-muted">…and {plan.moves.length - 30} more</li>}
                        </ul>
                      </details>
                    )}
                  </li>
                )
              })}
            </ul>
          </>
        )}
      </div>
    </Dialog>
  )
}
