import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import { type Schemas } from '../api/client'
import { useMe, useLibraries, useOwnLibrary, useReadOwnLibrary, useSetPreferences } from '../api/hooks'
import { closeGetStarted, setGetStartedWaiting, useGetStartedAsked, useStepHolds } from '../getStarted'
import { useImportWizard } from '../importWizard'
import { FoldersCard } from '../pages/FoldersPage'
import { ConnectedServer, FromPlexCard, OwnFolderCard, OwnLibraryCard } from '../pages/LibrariesPage'
import { Dialog } from './Dialog'
import { PlexImportSteps } from './ImportWizard'
import { pillClass, cardGrid } from './looks'
import { OpenNetworkCard } from './OpenNetworkCard'
import { TourButtons } from './Tour'
import { Button, Card, Notice, Spinner } from './ui'

/**
 * Get started: a short run of steps for a new Humpback, each one skippable and all of them
 * in Settings afterwards. Where your music is; what to bring with you from Plex; your
 * listening history from Last.fm or ListenBrainz; how the sound is analysed; whether to take
 * part in humpback.network (asked, never assumed); and where to go from there. The order matters: the analysis starts with what's played most, so the history
 * comes before it.
 *
 * A new account has it open by itself till Done, and where it was left: stopped part way (the
 * music folder missing from .env, say, and Humpback started again), it picks up at that step.
 * Later puts it off till the next visit. (An account from before it kept its place: open by
 * itself till there's a library.) And from the library pages' "Get started" button. Someone who isn't an admin has
 * only the steps that are theirs: the library, where there's a Plex server of their own to
 * bring their ratings and plays over from, and their history.
 *
 * A step that has to finish first holds Next (and the steps after it) and says why: the
 * music folder till it's been read; the Plex import while it syncs or brings things over
 * (`useHoldStep`). Importing scrobbles holds nothing: it carries on by itself.
 */

const LATER = 'humpback-get-started-later'

// (Loaded when their step is opened: they're parts of Settings pages.)
const ScrobbleImports = lazy(() => import('./ScrobbleImports').then((m) => ({ default: m.ScrobbleImports })))
const Analyser = lazy(() => import('../pages/SonicPage').then((m) => ({ default: m.Analyser })))
const AnalysisStart = lazy(() => import('../pages/SonicPage').then((m) => ({ default: m.AnalysisStart })))

type Step = { id: string; name: string; about: string; body: ReactNode }
type Own = { id?: number; failed: boolean; server?: Schemas['LibraryOut'] }

/** The first step's body: the music folders and their settings (admins), or the library
 * that's here (everyone else). */
function Music({ admin, own }: { admin: boolean; own: Own }) {
  if (!admin)
    return own.server ? (
      <OwnFolderCard server={own.server} />
    ) : (
      <Notice>There&rsquo;s no music here yet: the admin sets it up. Come back once there is.</Notice>
    )
  return (
    <div className="space-y-4">
      <div className={cardGrid}>
        <FoldersCard libraryId={own.id} />
        <OwnLibraryCard />
      </div>
      {own.failed && (
        <Notice tone="warn">
          Once the folder&rsquo;s mounted, start Humpback again (docker compose up -d) and read it here: Get started picks up where it left
          off.
        </Notice>
      )}
    </div>
  )
}

/** Someone who isn't an admin: their own ratings and plays, from a Plex server of theirs. */
function MineFromPlex() {
  const plex = (useLibraries().data ?? []).filter((s) => s.kind !== 'own')
  if (plex.length === 0) return <FromPlexCard />
  return (
    <div className="space-y-4">
      {plex.map((server) => (
        <ConnectedServer key={server.id} server={server} />
      ))}
    </div>
  )
}

function steps(admin: boolean, own: Own): Step[] {
  const all: (Step | false)[] = [
    {
      id: 'music',
      name: 'Your music',
      about: admin
        ? 'Where your music is: one folder or several, read into one library. Everything works from that.'
        : 'The music here is this server’s library: everyone here plays from it, with their own ratings and plays.',
      body: <Music admin={admin} own={own} />,
    },
    {
      id: 'bring',
      name: 'Import data',
      about: admin
        ? 'Coming from Plex? Bring everyone’s ratings, play counts, playlists, pictures and more with you. Starting fresh: skip this.'
        : 'Coming from Plex? Bring your own ratings and play counts with you. Starting fresh: skip this.',
      body: admin ? (
        <Card title="Import data from Plex">
          <PlexImportSteps />
        </Card>
      ) : (
        <MineFromPlex />
      ),
    },
    {
      id: 'history',
      name: 'Import scrobbles',
      about:
        'What you’ve played before, wherever it was scrobbled: for your stats, and for the analysis to start with what you play most. Pick where it is; once it’s importing, go on whenever you like. Nothing to bring: skip this.',
      body: <ScrobbleImports />,
    },
    admin && {
      id: 'analysis',
      name: 'The analysis',
      about:
        'Humpback’s analyser listens to every track, for the DJs, the radios and what sounds alike. It’s a container of its own (started with the sonic profile), and takes its time: a quick pass first gets it useful soonest.',
      body: <Analyser />,
    },
    admin && {
      id: 'network',
      name: 'The network',
      about:
        'Humpback servers can help each other: what one has looked up, the others needn’t. Taking part is your choice, and can be changed in Settings → humpback.network.',
      body: <OpenNetworkCard logo />,
    },
    {
      id: 'done',
      name: 'Off you go',
      about: 'That’s the setting up. All of it is in Settings too, whenever you want to change it.',
      body: (
        <div className={cardGrid}>
          {admin && <AnalysisStart />}
          <Card title="Where things are">
            <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
              <li>Your music folder: Settings → Library → Folders.</li>
              <li>Your history, in and out: Settings → Import &amp; Export.</li>
              {admin && <li>The analysis, and teaching the dials your ear: Settings → Sonic analysis.</li>}
              <li>Other apps (Symfonium, Feishin and the like), and passkeys: Settings → Account.</li>
            </ul>
          </Card>
          <TourButtons />
        </div>
      ),
    },
  ]
  return all.filter((s): s is Step => Boolean(s))
}

/** Why the music step can't be left yet (admins): till the folder's been read, and found
 * some music. */
function musicHeld(admin: boolean, library: Schemas['OwnLibraryOut'] | undefined): string | null {
  if (!admin || !library) return null
  if (!library.folder) return 'Read your music folder first.'
  // (A re-scan of a library that has its tracks holds nothing: it can take hours.)
  if ((library.scan_status === 'queued' || library.scan_status === 'running') && library.tracks === 0)
    return 'Wait till the folder’s been read.'
  if (library.scan_status === 'failed') return 'The folder couldn’t be read: see above.'
  if (library.tracks === 0) return 'No music was found in the folder.'
  return null
}

export function GetStarted() {
  const servers = useLibraries()
  const me = useMe()
  const admin = Boolean(me.data?.is_admin)
  const library = useOwnLibrary(admin)
  const holds = useStepHolds()
  const { pathname } = useLocation()
  const asked = useGetStartedAsked()
  const importing = useImportWizard()
  const ready = Boolean(servers.data?.some((s) => s.music_section_keys.length > 0))
  const server = servers.data?.find((s) => s.kind === 'own')
  const save = useSetPreferences()
  const readAll = useReadOwnLibrary()
  const saved = me.data?.preferences?.get_started
  const finished = saved ? saved.done : ready
  const [later, setLater] = useState(() => Boolean(sessionStorage.getItem(LATER)))
  // Open by itself till it's been finished (unless put off this visit; not on Settings →
  // Library → Folders, where the same choices are), or when asked; then it stays open,
  // through its steps, till it's closed.
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState(0)
  const all = steps(admin, { id: server?.id, server, failed: library.data?.scan_status === 'failed' })
  // The steps that can be gone to: up to the first one that's holding.
  const held = (id: string) => (id === 'music' ? musicHeld(admin, library.data) : null) ?? holds[id] ?? null
  const holding = all.findIndex((s) => held(s.id))
  const reach = holding === -1 ? all.length - 1 : holding
  const wanted = asked || (servers.isSuccess && me.isSuccess && !finished && pathname !== '/settings/common/library/folders' && !later)
  // Put away unfinished: in the bell, at the step it was left at.
  const left =
    saved && !saved.done
      ? Math.max(
          0,
          all.findIndex((s) => s.id === saved.step),
        )
      : 0
  const away = servers.isSuccess && me.isSuccess && !finished && !open
  const waitingStep = away ? all[Math.min(left, all.length - 1)] : undefined
  useEffect(() => {
    setGetStartedWaiting(waitingStep ? { step: waitingStep.name, at: all.indexOf(waitingStep) + 1, of: all.length } : null)
  })
  if (wanted && !open) {
    setOpen(true)
    // Where it was left, as far as can be gone now.
    const left = saved && !saved.done ? all.findIndex((s) => s.id === saved.step) : -1
    setAt(Math.max(0, Math.min(left, reach)))
  }
  // (The import's window, opened from a step here, takes its place while it's up.)
  if (!open || (importing.open && !importing.minimised)) return null
  const index = Math.min(at, all.length - 1)
  const step = all[index]
  const last = step === all[all.length - 1]
  const why = held(step.id)
  const go = (i: number) => {
    setAt(i)
    if (saved && !saved.done) save.mutate({ get_started: { step: all[i].id, done: false } })
  }
  const close = (done = false) => {
    // (The first reading was quick, the tags alone: the rest is read now.)
    const scanning = library.data?.scan_status === 'queued' || library.data?.scan_status === 'running'
    if (admin && library.data?.tags_only && !scanning) readAll.mutate(null)
    closeGetStarted()
    setOpen(false)
    setAt(0)
    if (done && saved && !saved.done) save.mutate({ get_started: { step: step.id, done: true } })
    else if (!finished) {
      sessionStorage.setItem(LATER, '1')
      setLater(true)
    }
  }
  return (
    <Dialog title="Get started" subtitle={step.about} onClose={() => close()} panelClassName="max-h-[90dvh] w-full max-w-4xl">
      <div className="space-y-4">
        <ol className="flex flex-wrap gap-2 text-sm" aria-label="The steps">
          {all.map((s, i) => (
            <li key={s.id}>
              <button
                type="button"
                aria-current={s === step ? 'step' : undefined}
                disabled={i > reach}
                onClick={() => go(i)}
                className={`${pillClass(s === step ? 'accent' : 'plain', 'md')} disabled:cursor-not-allowed disabled:opacity-50`}
              >
                {i + 1}. {s.name}
              </button>
            </li>
          ))}
        </ol>
        <Suspense fallback={<Spinner />}>{step.body}</Suspense>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span>{index > 0 && <Button onClick={() => go(index - 1)}>Back</Button>}</span>
          <span className="flex items-center gap-2">
            {!finished && !last && (
              <Button variant="ghost" onClick={() => close()}>
                Later
              </Button>
            )}
            {last ? (
              <Button variant="primary" onClick={() => close(true)}>
                Done
              </Button>
            ) : (
              <Button variant="primary" disabled={Boolean(why)} onClick={() => go(index + 1)}>
                Next
              </Button>
            )}
          </span>
        </div>
        {why && !last && (
          <p className="text-right text-sm text-muted" role="status">
            {why}
          </p>
        )}
      </div>
    </Dialog>
  )
}
