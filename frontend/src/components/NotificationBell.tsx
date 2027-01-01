import { focusOpener } from '../focus'
import { Tooltip } from './Tooltip'
import { useEffect, useId, useRef, useState } from 'react'
import { iconButton } from './looks'
import { Link } from 'react-router'
import { useNotificationActions, useNotifications } from '../api/notifications'
import { formatRelative } from '../format'
import { useArtworkJobStatus, useLyricsJobStatus } from '../api/artworkJobStatus'
import { ArtworkJobItem } from './ArtworkJobStatus'
import { LyricsJobItem } from './LyricsJobItem'
import { GetStartedBellItem, ImportBellItem } from './BellWindows'
import { useGetStartedWaiting } from '../getStarted'
import { useImportWizard } from '../importWizard'
import { POPOVER_PANEL, POPOVER_ROOT } from './headerPopover'
import { Button, Spinner } from './ui'
import { useAcceptShared } from '../api/federation'
import { errorMessage } from '../api/client'

/** How many of several shown as one are listed before the rest are asked for. */
const PARTS_SHOWN = 4

/** What each of several notifications shown as one says. */
function Parts({ parts }: { parts: { title: string; detail: string | null }[] }) {
  const [all, setAll] = useState(false)
  // (One more is shown rather than a button for it.)
  const shown = all || parts.length <= PARTS_SHOWN + 1 ? parts : parts.slice(0, PARTS_SHOWN)
  return (
    <>
      <ul className="mt-1 space-y-1.5">
        {shown.map((part, i) => (
          <li key={i} className="text-xs">
            <p>{part.title}</p>
            {part.detail && <p className="text-muted">{part.detail}</p>}
          </li>
        ))}
      </ul>
      {shown.length < parts.length && (
        <button type="button" onClick={() => setAll(true)} className="mt-1.5 text-xs text-muted hover:text-text">
          And {parts.length - shown.length} more
        </button>
      )}
    </>
  )
}

/** The bell in the header: a count of unread problems, and the list under it (with the
 * artwork job and lyrics lookup running on the server, and how far they've got, and the
 * windows put away here: Get started unfinished, the import from Plex). */
export function NotificationBell({ isAdmin }: { isAdmin: boolean }) {
  const notifications = useNotifications()
  const { read, dismiss, hide } = useNotificationActions()
  // A library offered: added from here, or ignored (it's still in Profile → Shared with you).
  const accept = useAcceptShared()
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const panel = useId()
  const job = useArtworkJobStatus()
  const lyrics = useLyricsJobStatus()
  const items = notifications.data?.items ?? []
  const unread = (notifications.data?.unread ?? 0) + (job.unread ? 1 : 0) + (lyrics.unread ? 1 : 0)
  const importing = useImportWizard()
  const away = Boolean(useGetStartedWaiting()) || (importing.open && importing.minimised)
  const running = job.running || lyrics.running || (importing.open && importing.minimised && Boolean(importing.working))

  // Close on a click elsewhere or Escape.
  useEffect(() => {
    if (!open) return
    // (Not while a dialog opened from it is up, like confirming a job's cancel: that's its own.)
    const dialogUp = () => document.querySelector('[aria-modal="true"]') !== null
    const onClick = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node) && !dialogUp()) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || dialogUp()) return
      focusOpener(root.current)
      setOpen(false)
    }
    document.addEventListener('mousedown', onClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  // Opening the list reads what's in it.
  const toggle = () => {
    const next = !open
    setOpen(next)
    const fresh = items.filter((n) => !n.read).flatMap((n) => n.ids)
    if (next && fresh.length) read.mutate(fresh)
    if (next) {
      job.markRead()
      lyrics.markRead()
    }
  }

  return (
    <div ref={root} className={POPOVER_ROOT}>
      <Tooltip content={open ? null : 'Notifications'}>
        <button
          type="button"
          onClick={toggle}
          aria-expanded={open}
          aria-controls={panel}
          aria-label={`Notifications${unread ? `: ${unread} new` : ''}${running ? ' (a job is running)' : ''}`}
          className={`relative ${iconButton}`}
        >
          <svg
            viewBox="0 0 24 24"
            className="size-5"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
            <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
          </svg>
          {(running || away) && unread === 0 && (
            <span className="absolute right-0.5 top-0.5 size-2 animate-pulse rounded-full bg-accent" aria-hidden />
          )}
          {unread > 0 && (
            <span className="absolute -right-0.5 -top-0.5 flex min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] font-bold leading-4 text-white tabular-nums">
              {unread > 9 ? '9+' : unread}
            </span>
          )}
        </button>
      </Tooltip>
      {open && (
        <div
          id={panel}
          className={`${POPOVER_PANEL} max-h-[70dvh] w-[min(22rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border border-border glass bg-surface p-2 shadow-xl`}
        >
          <p className="px-2 pb-1 pt-1 text-[13px] font-semibold text-muted">Notifications</p>
          {notifications.isPending ? (
            <Spinner small />
          ) : items.length === 0 && !job.job && !lyrics.job && !away ? (
            <p className="px-2 py-3 text-sm text-muted">No alerts. Amps are turned to 11.</p>
          ) : (
            <ul className="divide-y divide-border">
              <GetStartedBellItem onNavigate={() => setOpen(false)} />
              <ImportBellItem onNavigate={() => setOpen(false)} />
              {job.job && <ArtworkJobItem job={job.job} onClose={job.close} onNavigate={() => setOpen(false)} />}
              {lyrics.job && <LyricsJobItem job={lyrics.job} onClose={lyrics.close} onNavigate={() => setOpen(false)} />}
              {items.map((n) => {
                // (A fixed problem isn't listed: the server leaves it out.)
                return (
                  <li key={n.id} className="flex gap-2 px-2 py-2.5 text-sm">
                    <span
                      className={`mt-1.5 size-2 shrink-0 rounded-full ${n.level === 'error' ? 'bg-danger' : n.level === 'info' ? 'bg-accent' : 'bg-warn'}`}
                      aria-hidden
                    />
                    <div className="min-w-0 flex-1">
                      <p className="font-medium">{n.title}</p>
                      {n.detail && <p className="text-xs text-muted">{n.detail}</p>}
                      {n.parts.length > 0 && <Parts parts={n.parts} />}
                      {n.offer != null && (
                        <div className="mt-2 space-y-1.5">
                          <div className="flex items-center gap-2">
                            <Button
                              size="xs"
                              variant="primary"
                              round
                              busy={accept.isPending && accept.variables === n.offer}
                              onClick={() => accept.mutate(n.offer!)}
                            >
                              Add
                            </Button>
                            <Button size="xs" variant="ghost" round onClick={() => dismiss.mutate(n.ids)}>
                              Ignore
                            </Button>
                          </div>
                          {accept.error && accept.variables === n.offer && (
                            <p className="text-xs text-danger">{errorMessage(accept.error)}</p>
                          )}
                        </div>
                      )}
                      <p className="mt-1 flex flex-wrap items-center gap-x-3 text-xs text-muted">
                        <span>{formatRelative(n.updated_at)}</span>
                        {n.instance && <span>For admins</span>}
                        {n.link && n.offer == null && (
                          <Link to={n.link} onClick={() => setOpen(false)} className="text-accent hover:underline">
                            {n.level === 'info' ? 'Show' : 'Fix'}
                          </Link>
                        )}
                        {isAdmin && n.instance && (
                          <button type="button" onClick={() => hide.mutate(n.ids)} className="hover:text-text">
                            Hide for all admins
                          </button>
                        )}
                      </p>
                    </div>
                    {/* (An offer has Ignore instead.) */}
                    {n.offer == null && (
                      <button
                        type="button"
                        onClick={() => dismiss.mutate(n.ids)}
                        aria-label={`Dismiss: ${n.title}`}
                        className="self-start rounded px-1 text-muted hover:bg-surface-2 hover:text-text"
                      >
                        ×
                      </button>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}
