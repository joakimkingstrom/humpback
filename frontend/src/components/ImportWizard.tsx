import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useFilesSummary } from '../api/files'
import {
  useImportFromPlex,
  useLastImport,
  useUnpairedFromPlex,
  useMe,
  useOwnLibrary,
  useReadOwnLibrary,
  useLibraries,
  type ImportPart,
} from '../api/hooks'
import { useSyncStatus } from '../api/library'
import { formatRelative } from '../format'
import { useHoldStep } from '../getStarted'
import { closeImportWizard, minimiseImportWizard, openImportWizard, useImportWizard } from '../importWizard'
import { ARTIST_PICTURES, AvailableServers, SectionPicker } from '../pages/LibrariesPage'
import { Dialog } from './Dialog'
import { SyncPanel } from './library'
import { pillClass } from './looks'
import { PlexSync } from './PlexSync'
import { PlexFiles } from './PlexFiles'
import { Select } from './Select'
import { Button, Help, Notice, ProgressBar, Spinner } from './ui'

/**
 * Bringing things over from Plex, as a run of steps in a window of its own: connect the
 * server, pick its music and let it sync, bring over what's chosen of everyone's ratings,
 * play counts, playlists and radio stations, and watch the artists' pictures come. It's done once or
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

/** What can come over, each on or off. */
const PARTS: { id: ImportPart; label: string; about: string }[] = [
  { id: 'ratings', label: 'Ratings', about: 'Everyone’s stars. A rating made here since is kept.' },
  { id: 'plays', label: 'Play counts', about: 'How often each track was played and skipped, and when last.' },
  { id: 'playlists', label: 'Playlists', about: 'Read from Plex now. One whose name someone already has here is left alone.' },
  { id: 'stations', label: 'Radio stations', about: 'The stations people made in Humpback from this Plex library.' },
  { id: 'similar', label: 'Similar artists', about: 'Who Plex says each artist is similar to, for their pages.' },
  {
    id: 'about',
    label: 'What Plex knew about the music',
    about:
      'Each album’s and artist’s styles and moods, whether an album is live, a compilation, an EP…, how popular each track is, the artists’ biographies and countries, the albums’ reviews, labels and critic ratings, and when everything was added.',
  },
  { id: 'pictures', label: 'Artists’ pictures', about: 'Plex’s picture of each artist, and the large one on their page.' },
]
const ALL = PARTS.map((p) => p.id)

/** "a, b and c". */
const listed = (things: string[]) =>
  things.length > 1 ? `${things.slice(0, -1).join(', ')} and ${things[things.length - 1]}` : (things[0] ?? '')

export function ImportWizard() {
  const { open, minimised } = useImportWizard()
  const admin = Boolean(useMe().data?.is_admin)
  if (!open || !admin) return null
  return <Wizard minimised={minimised} />
}

/** Where bringing things over from Plex has got to, and each step's part: for the window's
 * steps, and for Get started, which shows them one under another as they're reached.
 * `onBrought`: what to do once it's brought over (the window goes to its last step). */
function usePlexImport(onBrought?: () => void) {
  const servers = useLibraries()
  const plex = servers.data?.filter((s) => s.kind !== 'own') ?? []
  const [chosen, setChosen] = useState<number | null>(null)
  const server = plex.find((s) => s.id === chosen) ?? plex[0]
  const sync = useSyncStatus(server?.id ?? null)
  const library = useOwnLibrary(true)
  const last = useLastImport()
  const bring = useImportFromPlex()
  const [parts, setParts] = useState<Set<ImportPart>>(new Set(ALL))
  const togglePart = (id: ImportPart) =>
    setParts((now) => {
      const next = new Set(now)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })

  const picked = Boolean(server?.music_section_keys.length)
  const syncing = Boolean(sync.data?.active)
  const synced = picked && Boolean(sync.data?.last_sync_at) && !syncing
  const came = server && last.data?.library_id === server.id ? last.data : null
  const fetching = Boolean(came && !came.pictures_done)
  // Where it has got to, by what's been done.
  const reached = !server ? 0 : !synced ? 1 : !came ? 2 : 3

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

  const own = library.data
  const reading = own?.scan_status === 'queued' || own?.scan_status === 'running'
  const bodies: ReactNode[] = [
    <Connect key="connect" plex={plex} server={server} choose={setChosen} loading={servers.isPending} />,
    server ? (
      <div key="library" className="space-y-4">
        <SectionPicker server={server} />
        {picked && <SyncPanel libraryId={server.id} compact />}
        <p className="text-sm text-muted">
          Ratings and play counts come over as Plex was last synced, so let a sync finish first. A large library takes a while: put this
          away meanwhile, it carries on.
        </p>
      </div>
    ) : null,
    server ? (
      <div key="bring" className="space-y-4 text-sm">
        <p className="text-muted">
          Choose what comes over from {server.name} to the music folder&rsquo;s library. Tracks are matched by their files, or by artist,
          album and title. Nothing is taken away on either side, so it can be done again.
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
            <PlexTags libraryId={server.id} />
            <FolderRead own={own} reading={reading} />
            <fieldset className="space-y-2">
              <legend className="mb-2 font-medium">What comes over</legend>
              {PARTS.map((p) => (
                <label key={p.id} className="flex items-start gap-2">
                  <input type="checkbox" className="mt-0.5" checked={parts.has(p.id)} onChange={() => togglePart(p.id)} />
                  <span>
                    {p.label}
                    <span className="block text-xs text-muted">{p.about}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            {parts.has('pictures') && (
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span id="import-artist-pictures" className="text-muted">
                  Which picture comes first when an artist has both an artist.jpg in the music folder and one from Plex. (Changing it reads
                  the folder again.)
                </span>
                <PicturesFirst own={own} disabled={reading} />
              </div>
            )}
            <Button
              variant="primary"
              busy={bring.isPending}
              disabled={reading || own.tracks === 0 || !synced || parts.size === 0}
              onClick={() => bring.mutate({ libraryId: server.id, parts: ALL.filter((p) => parts.has(p)) }, { onSuccess: onBrought })}
            >
              {came ? 'Bring it over again' : `Bring it over from ${server.name}`}
            </Button>
            {!synced && <p className="text-muted">Once {server.name} has been synced (the step before this).</p>}
            {synced && !reading && own.tracks === 0 && (
              <p className="text-muted">Once the folder has been read: there are no tracks here yet.</p>
            )}
            {parts.size === 0 && <p className="text-muted">Nothing is chosen to bring over.</p>}
            {bring.isError && <Notice tone="error">{errorMessage(bring.error)}</Notice>}
          </>
        )}
      </div>
    ) : null,
    came ? (
      <div key="done" className="space-y-4 text-sm">
        <Notice>
          {came.matched.toLocaleString()} of {came.server_name}&rsquo;s {came.tracks.toLocaleString()} tracks are here too.{' '}
          {brought(came) ? `${brought(came)} came over` : 'Only the pictures were asked for'} ({formatRelative(came.at)}).
        </Notice>
        {came.matched < came.tracks && <Unpaired libraryId={came.library_id} serverName={came.server_name} />}
        {!asked(came, 'pictures') ? null : came.pictures > 0 || came.pictures_fetched > 0 ? (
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
          That&rsquo;s all of it. It can be done again whenever there&rsquo;s more in Plex to bring, from Settings → Plex.
        </p>
      </div>
    ) : null,
  ]
  return { reached, bodies, working, doing, fetching, syncing, bringing: bring.isPending }
}

function Wizard({ minimised }: { minimised: boolean }) {
  const [at, setAt] = useState<number | null>(null)
  const { reached, bodies, working, doing, fetching } = usePlexImport(() => setAt(3))
  // A step chosen by hand stays chosen.
  const step = at ?? reached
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

  const body = bodies[step] ?? (
    <Notice>{step === 3 ? 'Nothing has been brought over yet: that’s the step before this.' : 'Connect a Plex server first.'}</Notice>
  )
  const lastStep = step === STEPS.length - 1
  return (
    <Dialog
      title="Import from Plex"
      subtitle="What you choose of everyone’s ratings, play counts, playlists, radio stations, similar artists, styles, moods, release types and artists’ pictures, brought over to the music folder’s library."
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

/** Get started's import from Plex: its steps one under another, each as it's reached, and
 * Get started's Next held while Plex syncs or things are brought over. */
export function PlexImportSteps() {
  const { reached, bodies, syncing, bringing } = usePlexImport()
  useHoldStep('bring', bringing ? 'Wait till it’s been brought over.' : syncing ? 'Wait till Plex has synced (or stop the sync).' : null)
  return (
    <div className="space-y-5">
      {bodies.slice(0, reached + 1).map((body, i) =>
        body ? (
          <section key={STEPS[i]} className="space-y-2" aria-label={STEPS[i]}>
            {i > 0 && <h3 className="border-t border-border pt-4 text-sm font-semibold">{STEPS[i]}</h3>}
            {body}
          </section>
        ) : null,
      )}
    </div>
  )
}

function Connect({
  plex,
  server,
  choose,
  loading,
}: {
  plex: Schemas['LibraryOut'][]
  server: Schemas['LibraryOut'] | undefined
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

type Came = Schemas['OwnImportLastOut']
const asked = (came: Came, part: ImportPart) => (came.parts ?? ALL).includes(part)

/** "2 ratings, 1 play count and 4 playlists": what came, of the parts asked for. */
function brought(came: Came): string {
  return listed(
    [
      asked(came, 'ratings') && count(came.ratings, 'rating'),
      asked(came, 'plays') && count(came.played, 'play count'),
      asked(came, 'playlists') && count(came.playlists, 'playlist'),
      asked(came, 'stations') && count(came.stations, 'radio station'),
      asked(came, 'similar') && `similar artists for ${count(came.similar ?? 0, 'artist')}`,
      asked(came, 'about') &&
        `styles, moods, a release type, a biography or a review for ${count(came.about ?? 0, 'album or artist', 'albums and artists')}`,
      asked(came, 'about') && (came.popular ?? 0) > 0 && `popularity for ${count(came.popular ?? 0, 'track', 'tracks')}`,
    ].filter((t): t is string => Boolean(t)),
  )
}

/** The music folder's state: while it's being read, a spinner and how far it has got; once
 * read, when that was, and the choice to read it again first (there's no need to when it was
 * read lately: only the tracks that are here can be matched). */
function FolderRead({ own, reading }: { own: Schemas['OwnLibraryOut']; reading: boolean }) {
  const read = useReadOwnLibrary()
  const progress = own.scan_progress as { step?: string; done?: number; total?: number } | undefined
  const done = progress?.done ?? 0
  const total = progress?.total ?? 0
  if (reading)
    return (
      <div className="space-y-2" role="status">
        <div className="flex items-center gap-2">
          <Spinner small />
          <span className="font-medium">Reading the music folder</span>
          <span className="text-muted">
            {progress?.step ?? 'Starting'}
            {total > 0 && `: ${done.toLocaleString()} of ${total.toLocaleString()}`}
          </span>
        </div>
        <ProgressBar label="Reading the music folder" done={done} total={total} />
        <p className="text-muted">Things can be brought over once it&rsquo;s done: only the tracks that are here by then can be matched.</p>
      </div>
    )
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <span>
        <span className="block font-medium">The music folder</span>
        <span className="block text-muted">
          {own.scan_status === 'failed'
            ? `Reading it failed${own.scan_error ? `: ${own.scan_error}` : '.'}`
            : `${count(own.tracks, 'track')}${own.scanned_at ? `, read ${formatRelative(own.scanned_at)}` : ''}. No need to read it again unless files have changed since.`}
        </span>
      </span>
      <Button size="sm" busy={read.isPending} onClick={() => read.mutate(null)}>
        Read it again
      </Button>
    </div>
  )
}

/** Plex's tags (titles, artists, albums, genres…) written into the files: the same tool as in
 * Settings, tucked away until asked for. It needs the Plex library's folder known here and
 * its files read: set up here where it isn't. */
function PlexTags({ libraryId }: { libraryId: number }) {
  const summary = useFilesSummary(libraryId)
  const [open, setOpen] = useState(false)
  if (!summary.data) return null
  const ready = summary.data.mapped && summary.data.files > 0
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span>
          <span className="block font-medium">
            <Help text="Titles, artists, albums, genres and the rest, where they were edited in Plex and the files differ. Do it first, then read the folder again.">
              Plex&rsquo;s tags, into the files
            </Help>
          </span>
        </span>
        <Button size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? 'Hide' : ready ? 'Choose tags' : 'Set up'}
        </Button>
      </div>
      {/* (Not set up yet: where Plex's folder is here, its files read, changing them allowed. Then the tags.) */}
      {open && (!ready || !summary.data.tag_editing) && <PlexFiles libraryId={libraryId} />}
      {open && ready && <PlexSync libraryId={libraryId} scope="library" canWrite={summary.data.tag_editing} />}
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

const UNPAIRED_PAGE = 200

/** The Plex library's tracks that are no track here: shown when asked for, a page at a time. */
function Unpaired({ libraryId, serverName }: { libraryId: number; serverName: string }) {
  const [shown, setShown] = useState(0)
  const found = useUnpairedFromPlex(libraryId, Math.max(shown, UNPAIRED_PAGE), shown > 0)
  if (shown === 0)
    return (
      <Button variant="ghost" onClick={() => setShown(UNPAIRED_PAGE)}>
        Show the tracks that aren’t here
      </Button>
    )
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { total, items } = found.data
  return (
    <div className="space-y-2">
      <p className="text-muted">
        {count(total, 'track')} of {serverName}’s {total === 1 ? 'is' : 'are'} no track here, by its file or by its names, so nothing came
        over for {total === 1 ? 'it' : 'them'}.
      </p>
      <ul aria-label="Tracks that aren’t here" className="max-h-64 divide-y divide-border overflow-y-auto rounded-lg border border-border">
        {items.map((t, i) => (
          <li key={i} className="truncate px-3 py-1.5" title={t.path ?? undefined}>
            {[t.artist, t.album, t.title].filter(Boolean).join(' · ')}
          </li>
        ))}
      </ul>
      {items.length < total && (
        <Button variant="ghost" busy={found.isFetching} onClick={() => setShown(shown + UNPAIRED_PAGE)}>
          Show more
        </Button>
      )}
    </div>
  )
}
