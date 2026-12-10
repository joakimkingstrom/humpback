import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useImportFromPlex, useLastImport, useMe, useOwnLibrary, useReadOwnLibrary, useServers } from '../api/hooks'
import { useSyncStatus } from '../api/library'
import { formatRelative } from '../format'
import { closeImportWizard, minimiseImportWizard, openImportWizard, useImportWizard } from '../importWizard'
import { ARTIST_PICTURES, AvailableServers, SectionPicker } from '../pages/ServersPage'
import { Dialog } from './Dialog'
import { SyncPanel } from './library'
import { pillClass } from './looks'
import { Select } from './Select'
import { Button, Notice, Spinner } from './ui'

/**
 * Bringing things over from Plex, as a run of steps in a window of its own: connect the
 * server, pick its music and let it sync, bring over everyone's ratings, play counts,
 * playlists and radio stations, and watch the artists' pictures come. It's done once or
 * twice in a Humpback's life, so it isn't a page of Settings: it's opened from the music
 * folder's card (and from Get started), can be put away as a pill at the bottom of the
 * window while a sync or the pictures take their time, and picks up where it was, since
 * where it has got to is read from what's been done.
 *
 * (Plex is the one place to bring things from so far. Another, a Jellyfin or a Navidrome,
 * would be a choice before these steps, with steps of its own.)
 */

const STEPS = ['Your Plex server', 'Its music', 'Bring it over', 'Done'] as const

const count = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString()} ${n === 1 ? one : many}`

export function ImportWizard() {
  const { open, minimised } = useImportWizard()
  const admin = Boolean(useMe().data?.is_admin)
  if (!open || !admin) return null
  return <Wizard minimised={minimised} />
}

function Wizard({ minimised }: { minimised: boolean }) {
  const servers = useServers()
  const plex = servers.data?.filter((s) => s.kind !== 'own') ?? []
  const [chosen, setChosen] = useState<number | null>(null)
  const server = plex.find((s) => s.id === chosen) ?? plex[0]
  const sync = useSyncStatus(server?.id ?? null)
  const library = useOwnLibrary(true)
  const last = useLastImport()
  const bring = useImportFromPlex()

  const picked = Boolean(server?.music_section_keys.length)
  const syncing = Boolean(sync.data?.active)
  const synced = picked && Boolean(sync.data?.last_sync_at) && !syncing
  const came = server && last.data?.server_id === server.id ? last.data : null
  const fetching = Boolean(came && !came.pictures_done)
  // Where it has got to, by what's been done; a step chosen by hand stays chosen.
  const reached = !server ? 0 : !synced ? 1 : !came ? 2 : 3
  const [at, setAt] = useState<number | null>(null)
  const step = at ?? reached

  const working = bring.isPending || syncing || fetching
  const doing = bring.isPending
    ? 'bringing things over'
    : syncing
      ? 'Plex is syncing'
      : fetching
        ? 'fetching artists’ pictures'
        : came
          ? 'done'
          : `step ${reached + 1} of ${STEPS.length}`

  if (minimised)
    return (
      <button
        type="button"
        onClick={openImportWizard}
        aria-label={`Import from Plex: ${doing}. Open it again`}
        className={`fixed bottom-28 right-4 z-30 flex items-center gap-2 shadow-lg max-md:bottom-20 ${pillClass('filled', 'md')}`}
      >
        {working && <Spinner small />}
        <span className="font-medium">Import from Plex</span>
        <span className="text-muted">{doing}</span>
      </button>
    )

  const own = library.data
  const reading = own?.scan_status === 'queued' || own?.scan_status === 'running'
  const bodies: ReactNode[] = [
    <Connect key="connect" plex={plex} server={server} choose={setChosen} loading={servers.isPending} />,
    server ? (
      <div key="library" className="space-y-4">
        <SectionPicker server={server} />
        {picked && <SyncPanel serverId={server.id} compact />}
        <p className="text-sm text-muted">
          Ratings and play counts come over as Plex was last synced, so let a sync finish first. A large library takes a while: put this
          away meanwhile, it carries on.
        </p>
      </div>
    ) : null,
    server ? (
      <div key="bring" className="space-y-4 text-sm">
        <p className="text-muted">
          Everyone&rsquo;s ratings, play counts, playlists and radio stations come over from {server.name} to the music folder&rsquo;s
          library, with Plex&rsquo;s pictures of the artists (their own, and the large one on their page). Tracks are matched by their
          files, or by artist, album and title. Nothing is taken away on either side, a rating made here since is kept, and a playlist whose
          name someone already has here is left alone, so it can be done again.
        </p>
        {library.isPending ? (
          <Spinner small />
        ) : !own?.folder ? (
          <Notice tone="warn">
            There&rsquo;s no music folder&rsquo;s library to bring things to yet. Set it up in{' '}
            <Link to="/settings/common/library/folders" onClick={minimiseImportWizard} className="text-accent underline">
              Settings → Library → Folders
            </Link>
            , and come back here.
          </Notice>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span id="import-artist-pictures">
                <span className="block font-medium">Artists&rsquo; pictures</span>
                <span className="block text-muted">
                  Which comes first when an artist has both an artist.jpg in the music folder and a picture from Plex.
                </span>
              </span>
              <PicturesFirst own={own} disabled={reading} />
            </div>
            {(reading || own.tracks === 0) && (
              <p className="text-muted">Once the folder has been read: only the tracks that are here by then can be matched.</p>
            )}
            <Button
              variant="primary"
              busy={bring.isPending}
              disabled={reading || own.tracks === 0 || !synced}
              onClick={() => bring.mutate(server.id, { onSuccess: () => setAt(3) })}
            >
              {came ? 'Bring it over again' : `Bring it over from ${server.name}`}
            </Button>
            {!synced && <p className="text-muted">Once {server.name} has been synced (the step before this).</p>}
            {bring.isError && <Notice tone="error">{errorMessage(bring.error)}</Notice>}
          </>
        )}
      </div>
    ) : null,
    came ? (
      <div key="done" className="space-y-4 text-sm">
        <Notice>
          {came.matched.toLocaleString()} of {came.server_name}&rsquo;s {came.tracks.toLocaleString()} tracks are here too.{' '}
          {count(came.ratings, 'rating')} and {count(came.played, 'play count')} came over, with {count(came.playlists, 'playlist')} and{' '}
          {count(came.stations, 'radio station')} ({formatRelative(came.at)}).
        </Notice>
        {came.pictures > 0 || came.pictures_fetched > 0 ? (
          came.pictures_done ? (
            <p className="text-muted">The pictures of {count(came.pictures_fetched, 'artist')} came over too.</p>
          ) : (
            <div className="flex items-center gap-3 text-muted">
              <Spinner small />
              <span>
                The pictures of {count(came.pictures, 'artist')} are being fetched from Plex now, and show up as they come. Put this away or
                close it: they carry on either way.
              </span>
            </div>
          )
        ) : (
          <p className="text-muted">There were no pictures of artists left to fetch.</p>
        )}
        <p className="text-muted">
          That&rsquo;s all of it. It can be done again whenever there&rsquo;s more in Plex to bring, from the music folder&rsquo;s card in
          Settings → Library → Folders.
        </p>
      </div>
    ) : null,
  ]
  const body = bodies[step] ?? (
    <Notice>{step === 3 ? 'Nothing has been brought over yet: that’s the step before this.' : 'Connect a Plex server first.'}</Notice>
  )
  const lastStep = step === STEPS.length - 1
  return (
    <Dialog
      title="Import from Plex"
      subtitle="Everyone’s ratings, play counts, playlists, radio stations and artists’ pictures, brought over to the music folder’s library."
      onClose={closeImportWizard}
      onMinimise={minimiseImportWizard}
      panelClassName="max-h-[90dvh] w-full max-w-2xl"
    >
      <div className="space-y-4">
        <ol className="flex flex-wrap gap-2 text-sm" aria-label="The steps">
          {STEPS.map((name, i) => (
            <li key={name}>
              <button
                type="button"
                aria-current={i === step ? 'step' : undefined}
                onClick={() => setAt(i)}
                className={pillClass(i === step ? 'accent' : i < reached ? 'filled' : 'plain', 'md')}
              >
                {i + 1}. {name}
              </button>
            </li>
          ))}
        </ol>
        {body}
        <div className="flex flex-wrap justify-between gap-2">
          <span>{step > 0 && <Button onClick={() => setAt(step - 1)}>Back</Button>}</span>
          <span className="flex gap-2">
            {lastStep ? (
              <Button variant="primary" onClick={closeImportWizard}>
                {fetching ? 'Close' : 'Done'}
              </Button>
            ) : (
              <Button variant="primary" disabled={step >= reached} onClick={() => setAt(step + 1)}>
                Next
              </Button>
            )}
          </span>
        </div>
      </div>
    </Dialog>
  )
}

function Connect({
  plex,
  server,
  choose,
  loading,
}: {
  plex: Schemas['ServerOut'][]
  server: Schemas['ServerOut'] | undefined
  choose: (id: number) => void
  loading: boolean
}) {
  if (loading) return <Spinner />
  return (
    <div className="space-y-4 text-sm">
      {plex.length > 0 ? (
        <div className="space-y-2">
          <p className="text-muted">
            {plex.length === 1 ? 'Connected, and the one to bring things over from:' : 'Bring things over from:'}
          </p>
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="The Plex server to bring things over from">
            {plex.map((s) => (
              <button
                key={s.id}
                type="button"
                role="radio"
                aria-checked={s === server}
                onClick={() => choose(s.id)}
                className={pillClass(s === server ? 'accent' : 'plain', 'md')}
              >
                {s.name}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <p className="text-muted">Connect the Plex server your music has been on. It&rsquo;s only read from: nothing in Plex changes.</p>
      )}
      <div>
        <p className="mb-1 font-medium">{plex.length > 0 ? 'Your other Plex servers' : 'Your Plex servers'}</p>
        <AvailableServers />
      </div>
    </div>
  )
}

function PicturesFirst({ own, disabled }: { own: Schemas['OwnLibraryOut']; disabled: boolean }) {
  const read = useReadOwnLibrary()
  return (
    <Select
      value={own.artist_pictures ?? 'folder'}
      options={ARTIST_PICTURES}
      onChange={(artist_pictures) => read.mutate({ folder: own.folder!, artist_pictures })}
      labelledBy="import-artist-pictures"
      size="sm"
      disabled={disabled || read.isPending}
    />
  )
}
