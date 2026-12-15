import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useState, type ReactNode } from 'react'
import { Tooltip } from '../components/Tooltip'
import { errorMessage, type Schemas } from '../api/client'
import { usePlexSignIn } from '../auth/plexSignIn'
import {
  keys,
  useAvailableServers,
  useConnectServer,
  useDisconnectServer,
  useImportMineFromPlex,
  useLastImport,
  useMe,
  useOwnLibrary,
  useReadOwnLibrary,
  useSetOwnSettings,
  useSections,
  useSelectSections,
  useLibraries,
} from '../api/hooks'
import { formatCount, formatRelative } from '../format'
import { openImportWizard } from '../importWizard'
import { fieldClass, cardGrid } from '../components/looks'
import { CountTiles, SyncPanel } from '../components/library'
import { Badge, Button, Card, Help, Notice, PageTitle, Spinner } from '../components/ui'
import { useConfirm } from '../components/Confirm'
import { Select } from '../components/Select'

const KIND_LABEL: Record<string, string> = {
  local: 'Local network',
  remote: 'Remote',
  relay: 'Plex relay (slow)',
}

export function SectionPicker({ server }: { server: Schemas['LibraryOut'] }) {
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

/** Your own ratings and play counts, from this Plex library to the library here (the rest of
 * what Plex knows is the admin's to bring over, for everyone). */
function BringMine({ libraryId }: { libraryId: number }) {
  const bring = useImportMineFromPlex()
  const came = bring.data
  return (
    <div className="space-y-2 border-t border-border pt-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="min-w-0 flex-1">
          <span className="block font-medium">
            <Help text="Import them into the library here, as they were when this library was last synced. Nothing is removed, so you can import again.">
              Your ratings and scrobbles
            </Help>
          </span>
        </span>
        <Button size="sm" variant="primary" busy={bring.isPending} onClick={() => bring.mutate(libraryId)}>
          Import
        </Button>
      </div>
      {came && (
        <p role="status" className="text-muted">
          {formatCount(came.matched)} of {formatCount(came.tracks)} tracks are here too. {formatCount(came.ratings)}{' '}
          {came.ratings === 1 ? 'rating' : 'ratings'} and {formatCount(came.played)} {came.played === 1 ? 'play count' : 'play counts'} came
          over{came.ratings + came.played === 0 ? ': everything was here already, or nothing was rated or played' : ''}.
        </p>
      )}
      {bring.isError && <Notice tone="error">{errorMessage(bring.error)}</Notice>}
    </div>
  )
}

export function ConnectedServer({ server }: { server: Schemas['LibraryOut'] }) {
  const connect = useConnectServer()
  const disconnect = useDisconnectServer()
  const [ask, asking] = useConfirm()
  const admin = Boolean(useMe().data?.is_admin)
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
          <SyncPanel libraryId={server.id} />
          {!admin && <BringMine libraryId={server.id} />}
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

export type CoverPx = NonNullable<Schemas['OwnLibraryIn']['cover_px']>
export const COVER_SIZES: { value: CoverPx; label: string }[] = [
  { value: 600, label: '600 pixels' },
  { value: 1000, label: '1000 pixels' },
  { value: 1500, label: '1500 pixels' },
  { value: 2000, label: '2000 pixels' },
  { value: 3000, label: '3000 pixels' },
  { value: 0, label: 'Original size' },
]

export const ARTIST_PICTURES: { value: NonNullable<Schemas['OwnLibraryIn']['artist_pictures']>; label: string }[] = [
  { value: 'folder', label: 'The music folder\u2019s' },
  { value: 'plex', label: 'Plex\u2019s' },
]

/** Humpback's own library: the music folder's files, by their tags, with no Plex in
 * between. An admin points it at the folder and has it read; everyone here sees it.
 * (Its covers and artists' pictures are `OwnLibraryCard`'s.) */
export function OwnFolderCard({ server, title }: { server?: Schemas['LibraryOut']; title?: string }) {
  const admin = Boolean(useMe().data?.is_admin)
  const library = useOwnLibrary(admin)
  const read = useReadOwnLibrary()
  const [folder, setFolder] = useState<string | null>(null)
  if (!admin)
    return server ? (
      <Card title={server.name}>
        <p className="text-sm text-muted">Scanned from this server&rsquo;s music folder. Everyone here sees it.</p>
      </Card>
    ) : null
  const now = library.data
  const typed = (folder ?? now?.folder ?? '/music').trim()
  const busy = now?.scan_status === 'queued' || now?.scan_status === 'running'
  return (
    <Card
      help="A library scanned straight from the music folder, using the files’ tags. Everyone here sees it, plays from it, and has their own ratings and scrobbles on it."
      title={title ?? now?.name ?? 'Your music'}
    >
      <div className="space-y-4">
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
                {!now?.folder ? 'Scan the folder' : typed === now.folder ? 'Re-scan' : 'Use this folder'}
              </Button>
            </form>
            {busy ? (
              <p className="text-sm text-muted">Scanning the folder: the library fills in as it goes, and this page updates.</p>
            ) : now?.scan_status === 'failed' ? (
              <Notice tone="error">The folder couldn&rsquo;t be scanned: {now.scan_error ?? 'unknown error'}</Notice>
            ) : now?.scanned_at ? (
              <p className="text-sm text-muted">Scan {formatRelative(now.scanned_at)}.</p>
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

/** Folder settings (admins): how large the music folder's covers are kept, and which of an
 * artist's pictures comes first. Nothing until the folder's been chosen. */
export function OwnLibraryCard({ children }: { children?: ReactNode }) {
  const admin = Boolean(useMe().data?.is_admin)
  const library = useOwnLibrary(admin)
  const set = useSetOwnSettings()
  const now = library.data
  const folder = now?.folder
  if (!admin || !folder) return null
  // (Changeable while the folder's read: the scan applies them once the files are read.)
  return (
    <Card title="Folder settings">
      <div className="space-y-4">
        {
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <span id="own-cover-size">
              <span className="block font-medium">
                <Help text="Album covers larger than the chosen size are scaled down.">Album artwork max size</Help>
              </span>
            </span>
            <Select
              value={(now?.cover_px ?? 1000) as CoverPx}
              options={COVER_SIZES}
              onChange={(cover_px) => set.mutate({ cover_px })}
              labelledBy="own-cover-size"
              size="sm"
              disabled={set.isPending}
            />
          </div>
        }
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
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
        <span className="block font-medium">{last ? `Imported from ${last.server_name}` : 'Coming from Plex?'}</span>
        <span className="block text-muted">
          {last
            ? `${formatRelative(last.at)}${last.pictures_done ? '' : ', and the artists’ pictures are still being fetched'}.`
            : 'Everyone’s ratings, play counts, playlists, and artist pictures can be imported.'}
        </span>
      </span>
      <Button onClick={openImportWizard}>{last ? 'Import again' : 'Import from Plex'}</Button>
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
        Connect to Plex to import your ratings, play counts, playlists, pictures, and more. You’ll still sign in with your username and
        password.
      </p>
      {state.phase === 'denied' && <Notice tone="warn">{state.message}</Notice>}
      {state.phase === 'error' && <Notice tone="error">{state.message}</Notice>}
      <Button variant="primary" onClick={() => void start()}>
        Connect a Plex account
      </Button>
    </div>
  )
}

/** You → Export & import (and Get started), for people who aren't admins: bringing their own
 * ratings and plays over from Plex. Their Plex account, then the server; once one's
 * connected, its card, to pick its music, sync it and import from it. (An admin imports
 * everyone's, from Library → Tools.) */
export function FromPlexCard() {
  const me = useMe().data
  const plex = (useLibraries().data ?? []).filter((s) => s.kind !== 'own')
  if (!me || me.is_admin) return null
  if (plex.length > 0)
    return (
      <div className="space-y-4">
        {plex.map((server) => (
          <ConnectedServer key={server.id} server={server} />
        ))}
      </div>
    )
  return (
    <Card title="From Plex">
      <p className="mb-3 text-sm text-muted">
        Your ratings and play counts in Plex can be imported into the library here. Connect your Plex account and the server they&rsquo;re
        on, then import them.
      </p>
      <AvailableServers />
    </Card>
  )
}

/** Library → Tools (admins): importing from Plex, and the Plex servers connected for it, each
 * to disconnect once it's done with. */
export function PlexImportCard() {
  const plex = (useLibraries().data ?? []).filter((s) => s.kind !== 'own')
  const disconnect = useDisconnectServer()
  const [ask, asking] = useConfirm()
  return (
    <Card title="Import from Plex">
      <div className="space-y-4 text-sm">
        <div className="[&>div]:border-0 [&>div]:pt-0">
          <ImportEntry />
        </div>
        {plex.length > 0 && (
          <ul className="divide-y divide-border border-t border-border" aria-label="Plex servers connected">
            {plex.map((server) => (
              <li key={server.id} className="flex items-center justify-between gap-3 py-2.5">
                <span className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="font-medium">{server.name}</span>
                  {server.is_owner && <Badge tone="accent">Owner</Badge>}
                </span>
                <Button
                  size="sm"
                  variant="danger"
                  busy={disconnect.isPending && disconnect.variables === server.id}
                  onClick={() =>
                    ask({
                      title: `Disconnect ${server.name}?`,
                      body: 'Humpback stops using this server. What was imported from it stays.',
                      yes: 'Disconnect',
                      danger: true,
                      then: () => disconnect.mutate(server.id),
                    })
                  }
                >
                  Disconnect
                </Button>
              </li>
            ))}
          </ul>
        )}
        {disconnect.isError && <Notice tone="error">{errorMessage(disconnect.error)}</Notice>}
        {asking}
      </div>
    </Card>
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
            {!server.allowed && <p className="text-xs text-muted">Not approved by this server&apos;s admin.</p>}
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
export function LibrariesPage({ firstRun = false, bare = false }: { firstRun?: boolean; bare?: boolean }) {
  const servers = useLibraries()

  return (
    <>
      {bare ? null : firstRun ? (
        <PageTitle help="Humpback plays from its own music folder. You can connect a Plex server to import metadata from it.">
          Get started
        </PageTitle>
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
        <Card title="Import data from Plex">
          <AvailableServers />
        </Card>
      </div>
    </>
  )
}
