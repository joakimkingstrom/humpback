import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { Tooltip } from '../components/Tooltip'
import { errorMessage, type Schemas } from '../api/client'
import { usePlexSignIn } from '../auth/plexSignIn'
import {
  keys,
  useAvailableServers,
  useConnectServer,
  useDisconnectServer,
  useLastImport,
  useMe,
  useMusicFolder,
  useOwnLibrary,
  useReadOwnLibrary,
  useSections,
  useSelectSections,
  useServers,
} from '../api/hooks'
import { formatRelative } from '../format'
import { openImportWizard } from '../importWizard'
import { fieldClass, cardGrid, iconButton } from '../components/looks'
import { CountTiles, SyncPanel } from '../components/library'
import { Badge, Button, Card, Notice, PageTitle, Spinner } from '../components/ui'
import { useConfirm } from '../components/Confirm'
import { Select } from '../components/Select'

const KIND_LABEL: Record<string, string> = {
  local: 'Local network',
  remote: 'Remote',
  relay: 'Plex relay (slow)',
}

export function SectionPicker({ server }: { server: Schemas['ServerOut'] }) {
  const sections = useSections(server.id)
  const select = useSelectSections(server.id)

  if (sections.isPending) return <Spinner small />
  if (sections.isError) return <Notice tone="error">{errorMessage(sections.error)}</Notice>
  if (sections.data.length === 0) {
    return <Notice tone="warn">This server has no music libraries.</Notice>
  }

  const selected = new Set(server.music_section_keys)
  const toggle = (key: string) => {
    const next = new Set(selected)
    if (next.has(key)) next.delete(key)
    else next.add(key)
    select.mutate([...next])
  }

  return (
    <fieldset className="space-y-2" disabled={select.isPending}>
      <legend className="mb-2 text-sm text-muted">Music libraries to use</legend>
      {sections.data.map((section) => (
        <label key={section.key} className="flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            className="size-4 accent-accent"
            checked={selected.has(section.key)}
            onChange={() => toggle(section.key)}
          />
          {section.title}
        </label>
      ))}
      {select.isError && <Notice tone="error">{errorMessage(select.error)}</Notice>}
    </fieldset>
  )
}

export function ConnectedServer({ server }: { server: Schemas['ServerOut'] }) {
  const connect = useConnectServer()
  const disconnect = useDisconnectServer()
  const [ask, asking] = useConfirm()
  return (
    <Card
      title={
        <span className="flex flex-wrap items-center gap-2">
          {server.name}
          {server.is_owner && <Badge tone="accent">Owner</Badge>}
          <Badge>{KIND_LABEL[server.connection_kind] ?? server.connection_kind}</Badge>
        </span>
      }
      action={
        // Stacked, the second one hanging into the space below (next to "Music libraries to
        // use"), so the title row stays one line high and the name keeps its room.
        <div className="relative h-9 w-28 shrink-0 self-start">
          <div className="absolute right-0 top-0 z-10 flex flex-col items-end gap-1">
            <Tooltip content="Find the best address for this server again">
              <Button variant="ghost" busy={connect.isPending} onClick={() => connect.mutate(server.machine_identifier)}>
                Reconnect
              </Button>
            </Tooltip>
            <Button
              variant="danger"
              busy={disconnect.isPending}
              onClick={() =>
                ask({
                  title: `Disconnect ${server.name}?`,
                  body: 'Humpback stops using this server.',
                  yes: 'Disconnect',
                  danger: true,
                  then: () => disconnect.mutate(server.id),
                })
              }
            >
              Disconnect
            </Button>
            {asking}
          </div>
        </div>
      }
    >
      <SectionPicker server={server} />
      {server.music_section_keys.length > 0 && (
        <div className="mt-5 space-y-4 border-t border-border pt-4">
          <h3 className="text-sm font-semibold">Library sync</h3>
          <SyncPanel serverId={server.id} />
          <p className="text-sm text-muted">
            Export this library with your ratings and plays from{' '}
            <Link to="/settings/you/data/library" className="text-accent underline">
              Export &amp; import
            </Link>
            .
          </p>
        </div>
      )}
      {connect.isError && (
        <div className="mt-3">
          <Notice tone="error">{errorMessage(connect.error)}</Notice>
        </div>
      )}
    </Card>
  )
}

type CoverPx = NonNullable<Schemas['OwnLibraryIn']['cover_px']>
const COVER_SIZES: { value: CoverPx; label: string }[] = [
  { value: 600, label: '600 pixels' },
  { value: 1000, label: '1000 pixels' },
  { value: 1500, label: '1500 pixels' },
  { value: 2000, label: '2000 pixels' },
  { value: 3000, label: '3000 pixels' },
  { value: 0, label: 'As large as they are' },
]

export const ARTIST_PICTURES: { value: NonNullable<Schemas['OwnLibraryIn']['artist_pictures']>; label: string }[] = [
  { value: 'folder', label: 'The folder\u2019s first' },
  { value: 'plex', label: 'Plex\u2019s first' },
]

/** Humpback's own library: the music folder's files, by their tags, with no Plex in
 * between. An admin points it at the folder and has it read; everyone here sees it.
 * (Its covers and artists' pictures are `OwnLibraryCard`'s.) */
export function OwnFolderCard({ server, title }: { server?: Schemas['ServerOut']; title?: string }) {
  const admin = Boolean(useMe().data?.is_admin)
  const library = useOwnLibrary(admin)
  const read = useReadOwnLibrary()
  const [folder, setFolder] = useState<string | null>(null)
  if (!admin)
    return server ? (
      <Card title={server.name}>
        <p className="text-sm text-muted">Read from this server&rsquo;s music folder. Everyone here sees it.</p>
      </Card>
    ) : null
  const now = library.data
  const typed = (folder ?? now?.folder ?? '/music').trim()
  const busy = now?.scan_status === 'queued' || now?.scan_status === 'running'
  return (
    <Card
      title={
        <span className="flex flex-wrap items-center gap-2">
          {title ?? now?.name ?? 'Your music'}
          <Badge>Humpback&rsquo;s own</Badge>
        </span>
      }
    >
      <div className="space-y-4">
        <p className="text-sm text-muted">
          A library read straight from the music folder, by the files&rsquo; tags, with no Plex in between. Everyone here sees it, plays
          from it, and has their own ratings and plays on it.
        </p>
        {library.isPending ? (
          <Spinner small />
        ) : library.isError ? (
          <Notice tone="error">{errorMessage(library.error)}</Notice>
        ) : (
          <>
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                read.mutate(typed === now?.folder ? null : { folder: typed })
              }}
            >
              <label className="min-w-0 flex-1">
                <span className="mb-1 block text-sm font-medium">The music folder, as the worker sees it</span>
                <input
                  type="text"
                  value={folder ?? now?.folder ?? '/music'}
                  spellCheck={false}
                  autoComplete="off"
                  onChange={(e) => setFolder(e.target.value)}
                  className={`w-full font-mono ${fieldClass}`}
                />
              </label>
              <Button type="submit" variant="primary" disabled={!typed.startsWith('/') || typed.length < 2} busy={read.isPending || busy}>
                {!now?.folder ? 'Read the folder' : typed === now.folder ? 'Read it again' : 'Use this folder'}
              </Button>
            </form>
            {busy ? (
              <p className="text-sm text-muted">Reading the folder: the library fills in as it goes, and this page follows.</p>
            ) : now?.scan_status === 'failed' ? (
              <Notice tone="error">The folder couldn&rsquo;t be read: {now.scan_error ?? 'unknown error'}</Notice>
            ) : now?.scanned_at ? (
              <p className="text-sm text-muted">Read {formatRelative(now.scanned_at)}.</p>
            ) : null}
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
          </>
        )}
      </div>
    </Card>
  )
}

const FolderIcon = ({ d }: { d: string }) => (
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
const LOCKED = 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3'
const UNLOCKED = 'M4 11h12v9H4zM13.5 11V7.5a3.5 3.5 0 0 1 7 0V9'
const TAKE_OUT = 'M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3'

/** The library's music folders (admins), once it has its first: each with how many files
 * were read from it, read again or taken out with a click, and another added below. They
 * make one library. */
export function MusicFoldersCard() {
  const admin = Boolean(useMe().data?.is_admin)
  const library = useOwnLibrary(admin)
  const change = useMusicFolder()
  const [path, setPath] = useState('')
  const [ask, confirm] = useConfirm()
  const now = library.data
  if (!admin || !now?.folder) return null
  const busy = now.scan_status === 'queued' || now.scan_status === 'running'
  const typed = path.trim()
  const folders = now.folders ?? []
  return (
    <Card title="More folders">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          The library can be read from several folders. They make one library: an artist with albums in two folders is one artist. When two
          folders have the same track of the same release, the earlier folder&rsquo;s file is the one played. A folder added is read only
          until its padlock is opened: tags, renaming, and pictures and lyrics beside the music leave its files alone.
        </p>
        <ul className="divide-y divide-border">
          {folders.map((f, i) => (
            <li key={f.id} className="flex items-center gap-3 py-2">
              <span className="min-w-0 flex-1">
                <span className="block truncate font-mono">{f.path}</span>
                <span className="block text-muted">
                  {f.files.toLocaleString()} {f.files === 1 ? 'file' : 'files'}
                  {i === 0 && folders.length > 1 ? ' · the first' : ''}
                  {f.tag_editing ? '' : ' · read only'}
                </span>
              </span>
              {/* (A library with one folder goes by "Allow changing files" alone.) */}
              {(folders.length > 1 || !f.tag_editing) && (
                <Tooltip
                  content={
                    f.tag_editing
                      ? 'Its files can be changed, when “Allow changing files” is on. Click to make it read only'
                      : 'Read only: its files are never changed. Click to allow changing them'
                  }
                >
                  <button
                    type="button"
                    aria-label={f.tag_editing ? `Make ${f.path} read only` : `Allow changing files in ${f.path}`}
                    aria-pressed={!f.tag_editing}
                    disabled={change.isPending}
                    onClick={() => change.mutate({ allow: f.id, on: !f.tag_editing })}
                    className={iconButton}
                  >
                    <FolderIcon d={f.tag_editing ? UNLOCKED : LOCKED} />
                  </button>
                </Tooltip>
              )}
              <Tooltip content="Read this folder again">
                <button
                  type="button"
                  aria-label={`Read ${f.path} again`}
                  disabled={busy || change.isPending}
                  onClick={() => change.mutate({ scan: f.id })}
                  className={iconButton}
                >
                  <FolderIcon d={READ_AGAIN} />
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
                    <FolderIcon d={TAKE_OUT} />
                  </button>
                </Tooltip>
              )}
            </li>
          ))}
        </ul>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            change.mutate({ path: typed }, { onSuccess: () => setPath('') })
          }}
        >
          <label className="min-w-0 flex-1">
            <span className="mb-1 block font-medium">Another folder, as the worker sees it</span>
            <input
              type="text"
              value={path}
              placeholder="/music2"
              spellCheck={false}
              autoComplete="off"
              onChange={(e) => setPath(e.target.value)}
              className={`w-full font-mono ${fieldClass}`}
            />
          </label>
          <Button type="submit" disabled={!typed.startsWith('/') || typed.length < 2 || busy} busy={change.isPending}>
            Add folder
          </Button>
        </form>
        <p className="text-muted">
          The folder has to be mounted in the worker (and in the media service, to play from it) at this path. In Docker, set MUSIC_MOUNT_2
          or MUSIC_MOUNT_3 in .env: they&rsquo;re mounted at /music2 and /music3.
        </p>
        {busy && <p className="text-muted">A folder is being read: folders can be added and taken out once it&rsquo;s done.</p>}
        {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
      </div>
      {confirm}
    </Card>
  )
}

/** The music folder's library (admins): how large its covers are kept, and which of an
 * artist's pictures comes first. Nothing until the folder's been chosen. */
export function OwnLibraryCard({ children }: { children?: ReactNode }) {
  const admin = Boolean(useMe().data?.is_admin)
  const library = useOwnLibrary(admin)
  const read = useReadOwnLibrary()
  const now = library.data
  const folder = now?.folder
  if (!admin || !folder) return null
  const busy = now?.scan_status === 'queued' || now?.scan_status === 'running'
  return (
    <Card title="Music folder’s library">
      <div className="space-y-4">
        {
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <span id="own-cover-size">
              <span className="block font-medium">Covers kept at</span>
              <span className="block text-muted">For where a cover is shown large. Another size makes them all again.</span>
            </span>
            {/* (Changed once the folder's been read: the scan under way makes them.) */}
            <Select
              value={(now?.cover_px ?? 1000) as CoverPx}
              options={COVER_SIZES}
              onChange={(cover_px) => read.mutate({ folder: folder, cover_px })}
              labelledBy="own-cover-size"
              size="sm"
              disabled={busy}
            />
          </div>
        }
        {
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <span id="own-artist-pictures">
              <span className="block font-medium">Artists&rsquo; pictures</span>
              <span className="block text-muted">
                Which comes first when an artist has both an artist.jpg in the folder and a picture brought over from Plex.
              </span>
            </span>
            <Select
              value={now?.artist_pictures ?? 'folder'}
              options={ARTIST_PICTURES}
              onChange={(artist_pictures) => read.mutate({ folder: folder, artist_pictures })}
              labelledBy="own-artist-pictures"
              size="sm"
              disabled={busy}
            />
          </div>
        }
        {read.isError && <Notice tone="error">{errorMessage(read.error)}</Notice>}
        {children}
      </div>
    </Card>
  )
}

/** The way in to bringing things over from Plex (components/ImportWizard): a line under the
 * music folder's own choices, which says when it was last done. */
export function ImportEntry() {
  const last = useLastImport().data
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4 text-sm">
      <span>
        <span className="block font-medium">{last ? `Brought over from ${last.server_name}` : 'Coming from Plex?'}</span>
        <span className="block text-muted">
          {last
            ? `${formatRelative(last.at)}${last.pictures_done ? '' : ', and the artists’ pictures are still being fetched'}.`
            : 'Everyone’s ratings, play counts, playlists, radio stations and artists’ pictures can come over.'}
        </span>
      </span>
      <Button onClick={openImportWizard}>{last ? 'Do it again' : 'Import from Plex'}</Button>
    </div>
  )
}

/** For an account with a name and a password and no Plex: attaching a Plex account, to
 * connect its servers (and bring things over from them). */
function ConnectPlex() {
  const qc = useQueryClient()
  const done = useCallback(() => void qc.invalidateQueries({ queryKey: keys.available }), [qc])
  const { state, start, cancel } = usePlexSignIn(done)
  if (state.phase === 'waiting') {
    return (
      <div className="space-y-3 text-sm">
        <div className="flex items-center gap-3 text-muted">
          <Spinner small /> Waiting for Plex…
        </div>
        <p className="text-xs text-muted">
          {state.where === 'browser'
            ? 'Finish signing in to Plex in your browser, then come back here.'
            : 'Finish signing in in the Plex window.'}
        </p>
        <Button variant="ghost" onClick={cancel}>
          Cancel
        </Button>
      </div>
    )
  }
  return (
    <div className="space-y-3 text-sm">
      <p className="text-muted">
        Your account here has no Plex account. Connect one to add its servers, and to bring your ratings, play counts and playlists over
        from them. You keep signing in with your name and password.
      </p>
      {state.phase === 'denied' && <Notice tone="warn">{state.message}</Notice>}
      {state.phase === 'error' && <Notice tone="error">{state.message}</Notice>}
      <Button variant="primary" onClick={() => void start(undefined, true)}>
        Connect a Plex account
      </Button>
    </div>
  )
}

export function AvailableServers() {
  const me = useMe().data
  const available = useAvailableServers()
  const connect = useConnectServer()
  const [connecting, setConnecting] = useState<string | null>(null)

  if (me && !me.plex) return <ConnectPlex />
  if (available.isPending) return <Spinner />
  if (available.isError) return <Notice tone="error">{errorMessage(available.error)}</Notice>

  const unconnected = available.data.filter((s) => !s.connected)
  if (unconnected.length === 0) {
    return (
      <p className="text-sm text-muted">
        {available.data.length === 0 ? 'No Plex servers were found on your account.' : 'All your servers are connected.'}
      </p>
    )
  }

  return (
    <ul className="divide-y divide-border">
      {unconnected.map((server) => (
        <li key={server.machine_identifier} className="flex items-center gap-3 py-3">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2 font-medium">
              {server.name}
              {server.owned && <Badge tone="accent">Owner</Badge>}
              {!server.online && <Badge>Offline</Badge>}
            </div>
            {!server.allowed && <p className="text-xs text-muted">Not approved by this instance&apos;s admin.</p>}
          </div>
          <Button
            variant="primary"
            disabled={!server.allowed}
            busy={connect.isPending && connecting === server.machine_identifier}
            onClick={() => {
              setConnecting(server.machine_identifier)
              connect.mutate(server.machine_identifier)
            }}
          >
            Connect
          </Button>
        </li>
      ))}
      {connect.isError && (
        <li className="pt-3">
          <Notice tone="error">{errorMessage(connect.error)}</Notice>
        </li>
      )}
    </ul>
  )
}

/** The servers you've connected, and yours to connect. `firstRun`: as the page a new person
 * starts on; `bare`: without a heading (in the Get started window, which has its own). */
export function ServersPage({ firstRun = false, bare = false }: { firstRun?: boolean; bare?: boolean }) {
  const servers = useServers()

  return (
    <>
      {bare ? null : firstRun ? (
        <PageTitle subtitle="Connect a Plex server and pick the music library Humpback should work with.">Get started</PageTitle>
      ) : (
        <p className="mb-4 text-sm text-muted">Plex servers connected to Humpback.</p>
      )}
      <div className={cardGrid}>
        <div className="space-y-4">
          {servers.isPending && <Spinner />}
          {servers.isError && <Notice tone="error">{errorMessage(servers.error)}</Notice>}
          {servers.data
            ?.filter((server) => server.kind !== 'own')
            .map((server) => (
              <ConnectedServer key={server.id} server={server} />
            ))}
          {servers.data && <OwnFolderCard server={servers.data.find((server) => server.kind === 'own')} />}
          <OwnLibraryCard>
            <ImportEntry />
          </OwnLibraryCard>
        </div>
        <Card title="Your Plex servers">
          <AvailableServers />
        </Card>
      </div>
    </>
  )
}
