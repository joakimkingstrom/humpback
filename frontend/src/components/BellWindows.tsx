import { useMe, useOwnLibrary, useReadOwnLibrary, useSetPreferences } from '../api/hooks'
import { openGetStarted, useGetStartedWaiting } from '../getStarted'
import { closeImportWizard, openImportWizard, useImportWizard } from '../importWizard'
import { useConfirm } from './Confirm'
import { Spinner } from './ui'

/** A window put away in the bell: what it is and where it has got to, Open, and × to stop it
 * (asked first). */
function WindowItem({
  title,
  detail,
  working = false,
  onOpen,
  onStop,
}: {
  title: string
  detail: string
  working?: boolean
  onOpen: () => void
  onStop: () => void
}) {
  return (
    <li className="flex gap-2 px-2 py-2.5 text-sm">
      <span className={`mt-1.5 size-2 shrink-0 rounded-full bg-accent ${working ? 'animate-pulse' : ''}`} aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="flex items-center gap-2 font-medium">
          {title}
          {working && <Spinner small />}
        </p>
        <p className="text-xs text-muted">{detail}</p>
        <p className="mt-1 text-xs">
          <button type="button" onClick={onOpen} className="text-accent hover:underline">
            Open
          </button>
        </p>
      </div>
      <button
        type="button"
        onClick={onStop}
        aria-label={`Stop: ${title}`}
        className="self-start rounded px-1 text-muted hover:bg-surface-2 hover:text-text"
      >
        ×
      </button>
    </li>
  )
}

/** Get started, put away unfinished: opened again from here, or stopped (it then doesn't
 * open by itself again; the library page's button still opens it). */
export function GetStartedBellItem({ onNavigate }: { onNavigate: () => void }) {
  const waiting = useGetStartedWaiting()
  const me = useMe()
  const admin = Boolean(me.data?.is_admin)
  const library = useOwnLibrary(admin)
  const readAll = useReadOwnLibrary()
  const save = useSetPreferences()
  const [ask, asking] = useConfirm()
  if (!waiting) return null
  const stop = () =>
    ask({
      title: 'Stop Get started?',
      body: 'It won’t open by itself again. Every choice in it is in Settings too, and the library page’s Get started button opens it again.',
      yes: 'Stop it',
      then: () => {
        save.mutate({ get_started: { step: me.data?.preferences?.get_started?.step ?? 'music', done: true } })
        // (The first scan was a quick one: the rest is read now.)
        const scanning = library.data?.scan_status === 'queued' || library.data?.scan_status === 'running'
        if (admin && library.data?.tags_only && !scanning) readAll.mutate(null)
      },
    })
  return (
    <>
      <WindowItem
        title="Get started"
        detail={`Step ${waiting.at} of ${waiting.of}: ${waiting.step}`}
        onOpen={() => {
          onNavigate()
          openGetStarted()
        }}
        onStop={stop}
      />
      {asking}
    </>
  )
}

/** The import from Plex, put away: opened again from here, or stopped (its window closes;
 * what's under way on the server carries on, and what's been brought over stays). */
export function ImportBellItem({ onNavigate }: { onNavigate: () => void }) {
  const { open, minimised, doing, working } = useImportWizard()
  const admin = Boolean(useMe().data?.is_admin)
  const [ask, asking] = useConfirm()
  if (!open || !minimised || !admin) return null
  return (
    <>
      <WindowItem
        title="Import from Plex"
        detail={doing ? `${doing.charAt(0).toUpperCase()}${doing.slice(1)}` : 'Put away'}
        working={working}
        onOpen={() => {
          onNavigate()
          openImportWizard()
        }}
        onStop={() =>
          ask({
            title: 'Stop the import from Plex?',
            body: 'Its window closes. What’s been brought over stays, and anything already under way on the server (a Plex sync, artists’ pictures being fetched) finishes by itself. You can start it again from the library page.',
            yes: 'Stop it',
            then: closeImportWizard,
          })
        }
      />
      {asking}
    </>
  )
}
