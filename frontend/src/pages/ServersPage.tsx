import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'
import { Link } from 'react-router'
import { Tooltip } from '../components/Tooltip'
import { errorMessage, type Schemas } from '../api/client'
import { usePlexSignIn } from '../auth/plexSignIn'
import {
  keys,
  useAdminServers,
  useAvailableServers,
  useConnectServer,
  useDisconnectServer,
  useImportFromPlex,
  useMe,
  useOwnLibrary,
  useReadOwnLibrary,
  useSections,
  useSelectSections,
  useServers,
} from '../api/hooks'
import { formatRelative } from '../format'
import { fieldClass } from '../components/looks'
import { CountTiles, SyncPanel } from '../components/library'
import { Badge, Button, Card, Notice, PageTitle, Spinner } from '../components/ui'
import { useConfirm } from '../components/Confirm'
import { Select } from '../components/Select'

const KIND_LABEL: Record<string, string> = {
  local: 'Local network',
  remote: 'Remote',
  relay: 'Plex relay (slow)',
}

function SectionPicker({ server }: { server: Schemas['ServerOut'] }) {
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

function ConnectedServer({ server }: { server: Schemas['ServerOut'] }) {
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
            <Link to="/settings/export/library" className="text-accent underline">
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

const ARTIST_PICTURES: { value: NonNullable<Schemas['OwnLibraryIn']['artist_pictures']>; label: string }[] = [
  { value: 'folder', label: 'The folder\u2019s first' },
  { value: 'plex', label: 'Plex\u2019s first' },
]

/** Humpback's own library: the music folder's files, by their tags, with no Plex in
 * between. An admin points it at the folder and has it read; everyone here sees it. */
function OwnLibrary({ server }: { server?: Schemas['ServerOut'] }) {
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
          {now?.name ?? 'Your music'}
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
            {now?.folder && (
              <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                <span id="own-cover-size">
                  <span className="block font-medium">Covers kept at</span>
                  <span className="block text-muted">For where a cover is shown large. Another size makes them all again.</span>
                </span>
                {/* (Changed once the folder's been read: the scan under way makes them.) */}
                <Select
                  value={(now.cover_px ?? 1000) as CoverPx}
                  options={COVER_SIZES}
                  onChange={(cover_px) => read.mutate({ folder: now.folder!, cover_px })}
                  labelledBy="own-cover-size"
                  size="sm"
                  disabled={busy}
                />
              </div>
            )}
            {now?.folder && (
              <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                <span id="own-artist-pictures">
                  <span className="block font-medium">Artists&rsquo; pictures</span>
                  <span className="block text-muted">
                    Which comes first when an artist has both an artist.jpg in the folder and a picture brought over from Plex.
                  </span>
                </span>
                <Select
                  value={now.artist_pictures ?? 'folder'}
                  options={ARTIST_PICTURES}
                  onChange={(artist_pictures) => read.mutate({ folder: now.folder!, artist_pictures })}
                  labelledBy="own-artist-pictures"
                  size="sm"
                  disabled={busy}
                />
              </div>
            )}
            {read.isError && <Notice tone="error">{errorMessage(read.error)}</Notice>}
            {now?.folder && <FromPlex waiting={busy || now.tracks === 0} />}
          </>
        )}
      </div>
    </Card>
  )
}

/** The own library's card: bringing over everyone's ratings and play counts from a Plex
 * server's library (the same music, as Humpback last synced it). */
/** Bringing ratings, play counts and playlists over from a Plex server. `alone`: by itself (in
 * Get started), not under the music folder's own choices; then it says so when there's no
 * Plex server to bring anything from. `waiting`: the folder is being read, so it has to wait
 * (it stays where it is, with its buttons off, and says why). */
export function FromPlex({ alone = false, waiting = false }: { alone?: boolean; waiting?: boolean }) {
  const servers = useAdminServers()
  const bring = useImportFromPlex()
  const plex = servers.data?.filter((s) => s.machine_identifier !== 'own') ?? []
  if (plex.length === 0)
    return alone ? <p className="text-sm text-muted">Connect the Plex server your music was on first: it then shows here.</p> : null
  const got = bring.data
  return (
    <div className={alone ? 'space-y-2 text-sm' : 'space-y-2 border-t border-border pt-4 text-sm'}>
      {!alone && <p className="font-medium">Bring over from Plex</p>}
      <p className="text-muted">
        Everyone&rsquo;s ratings, play counts, playlists and radio stations from a Plex library with the same music, and its pictures of the
        artists (their own, and the large one on their page). Tracks are matched by their files, or by artist, album and title. Ratings and
        play counts are as Plex was last synced; playlists are read from Plex now, with the tracks that are here too. Nothing is taken away
        on either side, a rating made here since is kept, and a playlist whose name someone already has here is left alone, so it can be
        done again. The pictures are kept with Humpback&rsquo;s data, not in the music folder; which comes first when the folder has an
        artist.jpg too is yours to choose (Artists&rsquo; pictures, with the music folder).
      </p>
      <div className="flex flex-wrap gap-2">
        {plex.map((s) => (
          <Button
            key={s.id}
            busy={bring.isPending && bring.variables === s.id}
            disabled={bring.isPending || waiting}
            onClick={() => bring.mutate(s.id)}
          >
            From {s.name}
          </Button>
        ))}
      </div>
      {waiting && <p className="text-muted">Once the folder has been read: only the tracks that are here by then can be matched.</p>}
      {bring.isError && <Notice tone="error">{errorMessage(bring.error)}</Notice>}
      {got && (
        <Notice>
          {got.matched.toLocaleString()} of its {got.tracks.toLocaleString()} tracks are here too. {got.ratings.toLocaleString()}{' '}
          {got.ratings === 1 ? 'rating' : 'ratings'} and {got.played.toLocaleString()} play {got.played === 1 ? 'count' : 'counts'} came
          over, with {got.playlists.toLocaleString()} {got.playlists === 1 ? 'playlist' : 'playlists'} and {got.stations.toLocaleString()}{' '}
          radio {got.stations === 1 ? 'station' : 'stations'}.
          {got.pictures > 0 &&
            ` The pictures of ${got.pictures.toLocaleString()} ${got.pictures === 1 ? 'artist' : 'artists'} are being fetched from Plex now: they show up as they come.`}
        </Notice>
      )}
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
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-4">
          {servers.isPending && <Spinner />}
          {servers.isError && <Notice tone="error">{errorMessage(servers.error)}</Notice>}
          {servers.data
            ?.filter((server) => server.kind !== 'own')
            .map((server) => (
              <ConnectedServer key={server.id} server={server} />
            ))}
          {servers.data && <OwnLibrary server={servers.data.find((server) => server.kind === 'own')} />}
        </div>
        <Card title="Your Plex servers">
          <AvailableServers />
        </Card>
      </div>
    </>
  )
}
