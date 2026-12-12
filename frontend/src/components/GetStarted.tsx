import { lazy, Suspense, useState, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import { useMe, useServers } from '../api/hooks'
import { closeGetStarted, useGetStartedAsked } from '../getStarted'
import { openImportWizard, useImportWizard } from '../importWizard'
import { ServersPage } from '../pages/ServersPage'
import { Dialog } from './Dialog'
import { pillClass, cardGrid } from './looks'
import { OpenNetworkCard } from './OpenNetworkCard'
import { TourButtons } from './Tour'
import { Button, Card, Notice, Spinner } from './ui'

/**
 * Get started: a short run of steps for a new Humpback, each one skippable and all of them
 * in Settings afterwards. Where your music is; what to bring with you from Plex; your
 * listening history from Last.fm or ListenBrainz; how the sound is analysed; whether to take
 * part in the open network (asked, never assumed); and where to go from there. The order matters: the analysis starts with what's played most, so the history
 * comes before it.
 *
 * It opens by itself, once a visit, until there's a library (Later puts it off till the next
 * visit), and from the library pages' "Get started" button. Someone who isn't an admin has
 * only the steps that are theirs: the library, where there's a Plex server of their own to
 * bring their ratings and plays over from, and their history.
 */

const LATER = 'humpback-get-started-later'

// (Loaded when their step is opened: they're parts of Settings pages.)
const LastFmImportCard = lazy(() => import('../pages/ListeningSettingsPage').then((m) => ({ default: m.LastFmImportCard })))
const ListenBrainzImportCard = lazy(() => import('../pages/ListeningSettingsPage').then((m) => ({ default: m.ListenBrainzImportCard })))
const Analyser = lazy(() => import('../pages/SonicPage').then((m) => ({ default: m.Analyser })))

type Step = { id: string; name: string; about: string; body: ReactNode }

function steps(admin: boolean, ready: boolean, own: boolean): Step[] {
  const all: (Step | false)[] = [
    {
      id: 'music',
      name: 'Your music',
      about: admin
        ? 'Point Humpback at your music folder: everything works from that.'
        : 'The music here is this server’s library. Coming from Plex? Connect your server to bring your own ratings and play counts with you.',
      body: (
        <>
          <ServersPage bare />
          {ready && <Notice>Your library is being read now: it fills in as it goes.</Notice>}
        </>
      ),
    },
    admin && {
      id: 'bring',
      name: 'Bring it with you',
      about:
        'Coming from Plex? Everyone’s ratings, play counts, playlists, radio stations and artists’ pictures can come over to the music folder’s library.',
      body: own ? (
        <Card title="Import from Plex">
          <div className="space-y-3 text-sm">
            <p className="text-muted">
              A few steps of its own: connect the Plex server, let it sync, and bring things over. It can be put away while it works, and
              this comes back when it&rsquo;s closed.
            </p>
            <Button variant="primary" onClick={openImportWizard}>
              Open the import
            </Button>
          </div>
        </Card>
      ) : (
        <Notice>This is for a library read from a music folder: set the folder up in the first step, and come back here.</Notice>
      ),
    },
    {
      id: 'history',
      name: 'Your history',
      about:
        'What you’ve played before, from Last.fm or ListenBrainz: for your stats, and for the analysis to start with what you play most.',
      body: (
        <div className={cardGrid}>
          <LastFmImportCard isAdmin={admin} />
          <ListenBrainzImportCard />
        </div>
      ),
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
      body: <OpenNetworkCard />,
    },
    {
      id: 'done',
      name: 'Off you go',
      about: 'That’s the setting up. All of it is in Settings too, whenever you want to change it.',
      body: (
        <div className={cardGrid}>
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

export function GetStarted() {
  const servers = useServers()
  const me = useMe()
  const { pathname } = useLocation()
  const asked = useGetStartedAsked()
  const importing = useImportWizard()
  const ready = Boolean(servers.data?.some((s) => s.music_section_keys.length > 0))
  const own = Boolean(servers.data?.some((s) => s.kind === 'own'))
  const [later, setLater] = useState(() => Boolean(sessionStorage.getItem(LATER)))
  // Open by itself once the servers are known and none has a library (unless put off this
  // visit; not on Settings → Library → Folders, where the same choices are), or when asked; then it stays open,
  // through its steps, till it's closed.
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState(0)
  const wanted = asked || (servers.isSuccess && !ready && pathname !== '/settings/common/library/folders' && !later)
  if (wanted && !open) setOpen(true)
  // (The import's window, opened from a step here, takes its place while it's up.)
  if (!open || (importing.open && !importing.minimised)) return null
  const all = steps(Boolean(me.data?.is_admin), ready, own)
  const step = all[Math.min(at, all.length - 1)]
  const last = step === all[all.length - 1]
  const close = () => {
    closeGetStarted()
    setOpen(false)
    setAt(0)
    if (!ready) {
      sessionStorage.setItem(LATER, '1')
      setLater(true)
    }
  }
  return (
    <Dialog title="Get started" subtitle={step.about} onClose={close} panelClassName="max-h-[90dvh] w-full max-w-4xl">
      <div className="space-y-4">
        <ol className="flex flex-wrap gap-2 text-sm" aria-label="The steps">
          {all.map((s, i) => (
            <li key={s.id}>
              <button
                type="button"
                aria-current={s === step ? 'step' : undefined}
                onClick={() => setAt(i)}
                className={pillClass(s === step ? 'accent' : 'plain', 'md')}
              >
                {i + 1}. {s.name}
              </button>
            </li>
          ))}
        </ol>
        <Suspense fallback={<Spinner />}>{step.body}</Suspense>
        <div className="flex flex-wrap justify-between gap-2">
          <span>{at > 0 && <Button onClick={() => setAt(at - 1)}>Back</Button>}</span>
          <span className="flex gap-2">
            {!ready && !last && (
              <Button variant="ghost" onClick={close}>
                Later
              </Button>
            )}
            {last ? (
              <Button variant="primary" onClick={close}>
                Done
              </Button>
            ) : (
              <Button variant="primary" onClick={() => setAt(at + 1)}>
                Next
              </Button>
            )}
          </span>
        </div>
      </div>
    </Dialog>
  )
}
