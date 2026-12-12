import { useState } from 'react'
import { Link } from 'react-router'
import type { Schemas } from '../api/client'
import { useArtistMembers } from '../api/library'
import { Dialog } from './Dialog'
import { Tooltip } from './Tooltip'
import { Card, Spinner } from './ui'
import { menuProps } from '../player/quickMenu'

type Member = Schemas['BandMemberOut']

const year = (date: string | null) => date?.slice(0, 4) ?? ''

/** "since 1985", "1985–1990" (from MusicBrainz's dates, which may be just a year). */
function years(m: Member): string {
  if (m.current) return m.begin ? `since ${year(m.begin)}` : ''
  if (m.begin && m.end) return year(m.begin) === year(m.end) ? year(m.begin) : `${year(m.begin)}–${year(m.end)}`
  return m.end ? `until ${year(m.end)}` : m.begin ? `from ${year(m.begin)}` : ''
}

function Photo({ member, className }: { member: Member; className: string }) {
  if (member.photo)
    return <img src={member.photo} alt="" className={`pop-art pop-thin ${className} rounded-full bg-surface-2 object-cover`} />
  const initials = member.name
    .split(/\s+/)
    .map((w) => w[0])
    .slice(0, 2)
    .join('')
  return (
    <span
      aria-hidden
      className={`pop-art pop-thin ${className} flex items-center justify-center rounded-full bg-surface-2 text-xs font-semibold text-muted`}
    >
      {initials}
    </span>
  )
}

function MemberRow({ libraryId, member, onOpen }: { libraryId: number; member: Member; onOpen: () => void }) {
  const about = [member.instruments.join(', '), years(member)].filter(Boolean).join(' · ')
  return (
    <li className="flex items-center gap-3 py-1.5">
      <button
        type="button"
        onClick={onOpen}
        className="flex min-w-0 flex-1 items-center gap-3 text-left"
        aria-label={`About ${member.name}`}
      >
        <Photo member={member} className="size-10 shrink-0" />
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium hover:underline">{member.name}</span>
          {about && <span className="block truncate text-xs text-muted">{about}</span>}
        </span>
      </button>
      {member.rating_key && (
        <Tooltip content="Their own page in your library">
          <Link
            to={`/library/artists/${member.rating_key}`}
            aria-label={`${member.name} in your library`}
            {...menuProps({ kind: 'artist', libraryId, key: member.rating_key, title: member.name })}
            className="shrink-0 rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-text"
          >
            <svg
              viewBox="0 0 24 24"
              className="size-4"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
          </Link>
        </Tooltip>
      )}
    </li>
  )
}

function MemberDialog({ member, onClose }: { member: Member; onClose: () => void }) {
  const about = [member.instruments.join(', '), years(member), member.founder ? 'founding member' : null].filter(Boolean).join(' · ')
  return (
    <Dialog title={member.name} subtitle={about || undefined} onClose={onClose} panelClassName="max-h-[90dvh] w-full max-w-lg">
      <div className="space-y-4 text-sm">
        <div className="flex items-start gap-4">
          <Photo member={member} className="size-28 shrink-0" />
          <p className="leading-relaxed">{member.bio ?? 'Wikipedia has no article about them in English.'}</p>
        </div>
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          {member.page_url && (
            <a href={member.page_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
              Wikipedia (text: CC BY-SA)
            </a>
          )}
          {member.photo_page && (
            <a href={member.photo_page} target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
              Photo: Wikimedia Commons
            </a>
          )}
          <a
            href={`https://musicbrainz.org/artist/${member.mbid}`}
            target="_blank"
            rel="noopener noreferrer"
            className="underline hover:text-text"
          >
            MusicBrainz
          </a>
        </p>
      </div>
    </Dialog>
  )
}

/** A band's members (MusicBrainz), current ones first and past ones folded away; each opens a
 * short bio from Wikipedia. Nothing for solo artists. */
export function BandMembers({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const members = useArtistMembers(libraryId, artistKey)
  const [open, setOpen] = useState<Member | null>(null)
  const [past, setPast] = useState(false)
  const data = members.data
  if (data?.status !== 'done' && data?.status !== 'looking') return null
  if (data.status === 'looking')
    return (
      <Card title="Band members">
        <p className="flex items-center gap-2 text-sm text-muted" role="status">
          <Spinner small /> Looking them up on MusicBrainz…
        </p>
      </Card>
    )
  if (data.members.length === 0) return null
  const current = data.members.filter((m) => m.current)
  const former = data.members.filter((m) => !m.current)
  return (
    <Card title="Band members">
      {open && <MemberDialog member={open} onClose={() => setOpen(null)} />}
      {current.length > 0 ? (
        <ul>
          {current.map((m) => (
            <MemberRow key={m.mbid} libraryId={libraryId} member={m} onOpen={() => setOpen(m)} />
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">No current members.</p>
      )}
      {former.length > 0 && (
        <div className="mt-2 border-t border-border pt-2">
          <button
            type="button"
            aria-expanded={past}
            onClick={() => setPast((p) => !p)}
            className="flex items-center gap-1.5 text-sm text-muted hover:text-text"
          >
            <svg
              viewBox="0 0 16 16"
              className={`size-3 transition-transform ${past ? 'rotate-90' : ''}`}
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d="M6 4l4 4-4 4" />
            </svg>
            Past members ({former.length})
          </button>
          {past && (
            <ul className="mt-1">
              {former.map((m) => (
                <MemberRow key={m.mbid} libraryId={libraryId} member={m} onOpen={() => setOpen(m)} />
              ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  )
}
