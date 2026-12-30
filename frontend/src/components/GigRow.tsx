import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useGotTicket, useHideShow, useMakeGigPlaylist, useRemoveGig, useShareGig, useStarShow, type LiveShow } from '../api/live'
import { usePluginsInUse } from '../api/plugins'
import { formatCount, formatRelative } from '../format'
import { formatPrice, localDate } from '../live'
import { countryName } from '../places'
import { useConfirm } from './Confirm'
import { Dialog } from './Dialog'
import { OwnGigDialog } from './OwnGigDialog'
import { Tooltip } from './Tooltip'
import { Badge, Button } from './ui'
import { buttonClass } from './looks'

const SOURCE_NAMES: Record<string, string> = {
  jambase: 'JamBase',
  ticketmaster: 'Ticketmaster',
  datathistle: 'Data Thistle',
  calendar: 'your calendar link',
  own: 'your own gigs',
  network: 'another server',
}

const CALENDAR_SITES: [RegExp, string][] = [
  [/(^|\.)songkick\.com$/, 'Songkick'],
  [/(^|\.)bandsintown\.com$/, 'Bandsintown'],
]

/** A gig from someone's calendar link, named after the site its page is on ("Songkick"). */
function calendarSite(url: string): string {
  let host = ''
  try {
    host = new URL(url).hostname.toLowerCase()
  } catch {
    return 'Your calendar'
  }
  return CALENDAR_SITES.find(([re]) => re.test(host))?.[1] ?? (host.replace(/^www\./, '') || 'Your calendar')
}

const STATUS_LABEL: Record<string, string> = {
  cancelled: 'Cancelled',
  postponed: 'Postponed',
  rescheduled: 'Rescheduled',
  movedOnline: 'Moved online',
}

export function GigRow({
  show,
  libraryId,
  ticketPill = true,
}: {
  show: LiveShow
  libraryId: number | null
  /** The "Got a ticket" pill (not in a list of gigs you've got tickets for). */
  ticketPill?: boolean
}) {
  const day = localDate(show.start_date)
  const yours = new Set(show.artists.map((a) => a.name))
  const others = show.performers.filter((p) => !yours.has(p.name))
  const where = [show.venue, show.city, show.country ? countryName(show.country) : null].filter(Boolean).join(' · ')
  const price = formatPrice(show.price_min, show.price_max, show.currency)
  const status = STATUS_LABEL[show.status]
  const plugins = usePluginsInUse().data
  const sourceName = (source: string) => SOURCE_NAMES[source] ?? plugins?.find((p) => p.source === source)?.name ?? source
  const [first, ...more] = show.tickets
  // Other sources' links for the same show (one each).
  const extra = more.filter((t, i) => t.source !== first?.source && more.findIndex((o) => o.source === t.source) === i)
  const hide = useHideShow()
  const star = useStarShow()
  const starred = star.isPending ? star.variables.starred : show.starred
  const ticket = useGotTicket()
  const playlist = useMakeGigPlaylist()
  const [undoTicket, setUndoTicket] = useState(false)
  const share = useShareGig()
  const shared = share.isPending ? share.variables.shared === true : show.shared
  const remove = useRemoveGig()
  const [changing, setChanging] = useState(false)
  const [ask, asking] = useConfirm()
  const title = show.artists[0]?.name ?? show.name
  const gotTicket = starred && (ticket.isPending ? ticket.variables.gotTicket : show.got_ticket)
  return (
    // The buttons sit beside the name lines; the venue and the rest run on to the right edge
    // below them.
    <li
      className={`grid grid-cols-[3rem_minmax(0,1fr)_auto] items-start gap-x-3 p-3 transition-opacity ${hide.isPending ? 'opacity-40' : ''}`}
    >
      <div className="row-span-2 text-center">
        <div className="text-xs uppercase text-muted">{day.toLocaleDateString(undefined, { weekday: 'short' })}</div>
        <div className="text-xl font-bold tabular-nums leading-tight">{day.getDate()}</div>
        <div className="text-xs text-muted">{day.toLocaleDateString(undefined, { month: 'short' })}</div>
      </div>
      <div className="min-w-0 space-y-0.5 text-sm">
        <p className="font-medium">
          {show.artists.length === 0 && <span>{show.name}</span>}
          {show.artists.map((a, i) => (
            <span key={a.name}>
              {i > 0 && ', '}
              {a.library_id === libraryId && a.item_key != null ? (
                <Link
                  to={`/library/artists/${a.item_key}`}
                  className={a.headliner ? 'font-semibold hover:underline' : 'font-normal hover:underline'}
                >
                  {a.name}
                </Link>
              ) : (
                <span className={a.headliner ? 'font-semibold' : 'font-normal'}>{a.name}</span>
              )}
            </span>
          ))}
          {status && (
            <Badge tone="warn" className="ml-2">
              {status}
            </Badge>
          )}
          {gotTicket && ticketPill && (
            <button
              type="button"
              onClick={() => setUndoTicket(true)}
              className="ml-2 rounded-full bg-ok/15 px-2 py-0.5 text-xs font-medium text-ok hover:bg-ok/25"
              title="Change"
            >
              🎟 Got a ticket
            </button>
          )}
          {starred && !gotTicket && (
            <button
              type="button"
              onClick={() => ticket.mutate({ ids: show.ids, gotTicket: true })}
              className="ml-2 rounded-full border border-dashed border-border px-2 py-0.5 text-xs font-medium text-muted hover:border-ok hover:text-ok"
            >
              🎟 Got a ticket?
            </button>
          )}
          {show.is_new && (
            <span
              className="ml-2 rounded-full bg-accent/15 px-2 py-0.5 text-xs font-medium text-accent"
              title={show.first_seen_at ? `First found ${formatRelative(show.first_seen_at)}` : undefined}
            >
              New
            </span>
          )}
        </p>
        {(show.festival || others.length > 0) && (
          <p className="truncate text-muted">
            {show.festival ? show.name : null}
            {show.festival && others.length > 0 ? ' · ' : null}
            {others.length > 0 &&
              `with ${others
                .slice(0, 3)
                .map((p) => p.name)
                .join(', ')}${others.length > 3 ? `, and ${others.length - 3} more` : ''}`}
          </p>
        )}
      </div>
      <div className="col-start-2 col-span-2 row-start-2 mt-0.5 min-w-0 space-y-0.5 text-sm">
        <p className="text-muted">
          {where}
          {show.start_time && ` · ${show.start_time}`}
          {show.end_date && ` · until ${localDate(show.end_date).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })}`}
        </p>
        <p className="flex flex-wrap gap-x-3 text-xs text-muted">
          {show.distance_km != null && <span>{Math.round(show.distance_km)} km away</span>}
          {show.own && <span>Added by you</span>}
          {show.sources.includes('network') && <span>Shared by another server</span>}
          {price && <span className="font-medium text-text">{price}</span>}
          {extra.map((t) => (
            <a key={t.url} href={t.url} target="_blank" rel="nofollow noopener noreferrer" className="underline hover:text-accent">
              {t.source === 'calendar' ? calendarSite(t.url) : `Also on ${sourceName(t.source)}`}
            </a>
          ))}
        </p>
        {playlist.isError && <p className="text-xs text-danger">{errorMessage(playlist.error)}</p>}
        {share.isError && <p className="text-xs text-danger">{errorMessage(share.error)}</p>}
        {remove.isError && <p className="text-xs text-danger">{errorMessage(remove.error)}</p>}
        {playlist.isSuccess && (
          <p className="text-xs text-ok">
            {playlist.data.playlist_id
              ? `Playlist ready: ${formatCount(playlist.data.songs)} tracks${playlist.data.missing ? `, ${formatCount(playlist.data.missing)} not in your library` : ''}. `
              : 'None of the tracks they play lately are in your library.'}
            {playlist.data.playlist_id ? (
              <Link to="/library/playlists" className="underline">
                Playlists
              </Link>
            ) : null}
          </p>
        )}
      </div>
      <div className="col-start-3 row-start-1 flex items-center gap-1">
        {starred && (
          <Tooltip content="Add to your calendar">
            <a
              href={`/api/live/shows/${show.id}.ics`}
              download
              aria-label="Add to calendar"
              className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-text"
            >
              <CalendarIcon />
            </a>
          </Tooltip>
        )}
        {show.can_share && !show.hidden && (
          <Tooltip
            content={shared ? 'Shared with other servers. Click to stop sharing.' : 'Not shared with other servers. Click to share.'}
          >
            <button
              type="button"
              aria-pressed={shared}
              onClick={() => share.mutate({ ids: show.ids, shared: !shared })}
              disabled={share.isPending}
              aria-label={shared ? `Stop sharing ${title} with other servers` : `Share ${title} with other servers`}
              className={`rounded-lg p-1.5 hover:bg-surface-2 ${shared ? 'text-accent' : 'text-muted hover:text-text'}`}
            >
              <ShareIcon />
            </button>
          </Tooltip>
        )}
        {show.own && !show.hidden && (
          <>
            <Tooltip content="Change this gig">
              <button
                type="button"
                onClick={() => setChanging(true)}
                aria-label={`Change ${title}`}
                className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-text"
              >
                <PencilIcon />
              </button>
            </Tooltip>
            <Tooltip content="Remove this gig">
              <button
                type="button"
                onClick={() =>
                  ask({
                    title: `Remove ${title}?`,
                    body: shared ? 'It’s yours: removed here, and from other servers when they next sync.' : 'It’s yours: removed here.',
                    yes: 'Remove',
                    danger: true,
                    then: () => remove.mutate(show.id),
                  })
                }
                disabled={remove.isPending}
                aria-label={`Remove ${title}`}
                className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-danger"
              >
                <BinIcon />
              </button>
            </Tooltip>
          </>
        )}
        {show.artists.length > 0 && !show.hidden && (
          <Tooltip
            content={
              show.playlist_id
                ? 'Rebuild the playlist of what they’ve been playing lately'
                : 'Create a playlist of what they’ve been playing lately'
            }
          >
            <button
              type="button"
              onClick={() => playlist.mutate(show.id)}
              disabled={playlist.isPending}
              aria-label={show.playlist_id ? 'Rebuild the playlist for this gig' : 'Create a playlist for this gig'}
              className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-text disabled:animate-pulse"
            >
              <PlaylistIcon />
            </button>
          </Tooltip>
        )}
        {first && (
          <a
            href={first.url}
            target="_blank"
            rel="nofollow noopener noreferrer"
            className={buttonClass('secondary', 'sm')}
            title={first.seller ? `${gotTicket ? 'The gig' : 'Tickets'} on ${first.seller}` : undefined}
          >
            {/* Already got a ticket: the same page, for the gig's details. */}
            {first.is_ticket && !gotTicket ? 'Tickets' : 'Details'}
          </a>
        )}
        {show.hidden ? (
          <Tooltip content="Show this gig again">
            <button
              type="button"
              onClick={() => hide.mutate({ ids: show.ids, hidden: false })}
              disabled={hide.isPending}
              aria-label={`Unhide ${show.artists[0]?.name ?? show.name}`}
              className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-text"
            >
              <EyeIcon />
            </button>
          </Tooltip>
        ) : (
          <>
            <StarButton starred={starred} onClick={() => star.mutate({ ids: show.ids, starred: !starred })} />
            <Tooltip content={starred ? 'Hide this gig (and unstar it)' : 'Hide this gig'}>
              <button
                type="button"
                onClick={() => hide.mutate({ ids: show.ids, hidden: true })}
                disabled={hide.isPending}
                aria-label={`Hide ${show.artists[0]?.name ?? show.name} on ${day.toLocaleDateString(undefined, { day: 'numeric', month: 'long' })}`}
                className="rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-danger"
              >
                <HideIcon />
              </button>
            </Tooltip>
          </>
        )}
      </div>
      {hide.isError && <p className="col-span-3 mt-1 text-right text-xs text-danger">{errorMessage(hide.error)}</p>}
      {changing && <OwnGigDialog show={show} onClose={() => setChanging(false)} />}
      {asking}
      {undoTicket && (
        <Dialog title="No ticket after all?" onClose={() => setUndoTicket(false)}>
          <div className="space-y-4 text-sm">
            <p>
              Change {show.artists[0]?.name ?? show.name} on {day.toLocaleDateString(undefined, { day: 'numeric', month: 'long' })} to not
              having a ticket?
            </p>
            <div className="flex gap-2">
              <Button
                variant="primary"
                busy={ticket.isPending}
                onClick={() => ticket.mutate({ ids: show.ids, gotTicket: false }, { onSuccess: () => setUndoTicket(false) })}
              >
                I don’t have a ticket
              </Button>
              <Button variant="ghost" onClick={() => setUndoTicket(false)}>
                Keep it
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </li>
  )
}

/** Three dots joined: one thing going out to others. */
function ShareIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-[18px]" aria-hidden>
      <path d="M5.6 7.1l4.8-2.6M5.6 8.9l4.8 2.6" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
      <circle cx="4" cy="8" r="1.9" fill="none" stroke="currentColor" strokeWidth="1.4" />
      <circle cx="12" cy="3.8" r="1.9" fill="none" stroke="currentColor" strokeWidth="1.4" />
      <circle cx="12" cy="12.2" r="1.9" fill="none" stroke="currentColor" strokeWidth="1.4" />
    </svg>
  )
}

function PencilIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-[18px]" aria-hidden>
      <path
        d="M2.8 13.2l.6-2.9 7.3-7.3a1.3 1.3 0 0 1 1.8 0l.5.5a1.3 1.3 0 0 1 0 1.8l-7.3 7.3z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
    </svg>
  )
}

export function BinIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-[18px]" aria-hidden>
      <path
        d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5M6.8 7v3.8M9.2 7v3.8"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function CalendarIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-[18px]" aria-hidden>
      <rect x="2.5" y="3.5" width="11" height="10" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.4" />
      <path d="M2.5 6.5h11M5.5 2v3M10.5 2v3" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
    </svg>
  )
}

function PlaylistIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-[18px]" aria-hidden>
      <path d="M2.5 4h7M2.5 7.5h7M2.5 11h4.5" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" />
      <path d="M12 12.5V5l2 1" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="10.6" cy="12.6" r="1.4" fill="currentColor" />
    </svg>
  )
}

/** Star: keep a gig and put it in your calendar. */
function StarButton({ starred, onClick }: { starred: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={starred}
      aria-label={starred ? 'Starred' : 'Star'}
      title={starred ? 'Starred: kept and in your calendar' : 'Star: keep it and add it to your calendar'}
      onClick={onClick}
      className={`rounded-lg px-2 py-1 text-lg leading-none ${starred ? 'text-accent' : 'text-muted hover:text-text'}`}
    >
      {starred ? '★' : '☆'}
    </button>
  )
}

function HideIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-[18px]" aria-hidden>
      <path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  )
}

function EyeIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-[18px]" aria-hidden>
      <path
        d="M1.5 8s2.4-4.5 6.5-4.5S14.5 8 14.5 8 12.1 12.5 8 12.5 1.5 8 1.5 8z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
      <circle cx="8" cy="8" r="2" fill="none" stroke="currentColor" strokeWidth="1.4" />
    </svg>
  )
}
