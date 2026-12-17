import { useState } from 'react'
import { errorMessage, type Schemas } from '../api/client'
import { usePlaylistSearch } from '../api/playlists'
import { useChooseScrobbled, useScrobbledChoices, useScrobbledMissing } from '../api/stats'
import { formatCount } from '../format'
import { Dialog } from './Dialog'
import { OutsideArtist } from './QuickMenu'
import { Tooltip } from './Tooltip'
import { Notice, Spinner } from './ui'
import { fieldClass } from './looks'

type Missing = Schemas['ScrobbledArtistOut']

/**
 * Scrobbled, not in your library: the artists you've listened to most (Plex plays and
 * imported Last.fm and ListenBrainz scrobbles) that the library doesn't have, each with the
 * menu for an artist who isn't in it (Add to Lidarr…, Last.fm, gigs). Each can be hidden, or
 * linked to one of the library's artists when it's them under another name (their listens
 * then count as that artist's); both are undone from "Hidden and linked" below. `rows`: as
 * many as fit.
 */
export function ScrobbledMissing({ libraryId, rows = 10, folded = true }: { libraryId: number; rows?: number; folded?: boolean }) {
  const found = useScrobbledMissing(libraryId)
  const choose = useChooseScrobbled()
  const [linking, setLinking] = useState<Missing | null>(null)
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const artists = found.data.slice(0, rows)
  const icon =
    'flex size-7 shrink-0 items-center justify-center rounded-md text-muted opacity-0 hover:bg-surface-2 focus-visible:opacity-100 group-hover:opacity-100'
  return (
    <div className="space-y-3">
      {artists.length === 0 ? (
        <p className="text-sm text-muted">Every artist you&rsquo;ve listened to is in your library.</p>
      ) : (
        <ol className="space-y-1" aria-label="Scrobbled, not in your library">
          {artists.map((a, i) => (
            <li key={a.key} className="group flex items-center gap-2 text-sm">
              <span className="w-5 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}</span>
              <OutsideArtist
                libraryId={libraryId}
                name={a.name}
                className="min-w-0 flex-1 truncate rounded px-1 py-1 text-left font-medium hover:bg-surface-2"
              />
              <Tooltip content="They’re in your library under another name: link them">
                <button
                  type="button"
                  aria-label={`Link ${a.name} to an artist in your library`}
                  onClick={() => setLinking(a)}
                  className={`${icon} hover:text-text`}
                >
                  <svg
                    viewBox="0 0 24 24"
                    className="size-4"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden
                  >
                    <path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1" />
                  </svg>
                </button>
              </Tooltip>
              <span className="shrink-0 text-xs text-muted tabular-nums">
                {formatCount(a.listens)} {a.listens === 1 ? 'scrobble' : 'scrobbles'}
              </span>
              <Tooltip content="Hide them from this list">
                <button
                  type="button"
                  aria-label={`Hide ${a.name}`}
                  onClick={() => choose.mutate({ key: a.key, name: a.name, choice: 'hide' })}
                  className={`${icon} hover:text-danger`}
                >
                  <svg
                    viewBox="0 0 24 24"
                    className="size-4"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={2}
                    strokeLinecap="round"
                    aria-hidden
                  >
                    <path d="M6 6l12 12M18 6 6 18" />
                  </svg>
                </button>
              </Tooltip>
            </li>
          ))}
        </ol>
      )}
      {choose.isError && <Notice tone="error">{errorMessage(choose.error)}</Notice>}
      {folded && <Chosen />}
      {linking && <LinkDialog libraryId={libraryId} artist={linking} onClose={() => setLinking(null)} />}
    </div>
  )
}

/** The ones hidden or linked, folded away, each with a way back. */
function Chosen() {
  const [open, setOpen] = useState(false)
  const choices = useScrobbledChoices()
  const choose = useChooseScrobbled()
  const list = choices.data ?? []
  if (!list.length) return null
  return (
    <div className="border-t border-border pt-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 text-xs text-muted hover:text-text"
      >
        <svg
          viewBox="0 0 16 16"
          className={`size-3 transition-transform ${open ? 'rotate-90' : ''}`}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M6 4l4 4-4 4" />
        </svg>
        Hidden and linked ({list.length})
      </button>
      {open && (
        <ul className="mt-2 space-y-1" aria-label="Hidden and linked">
          {list.map((c) => (
            <li key={c.key} className="flex items-center gap-2 text-sm">
              <span className="min-w-0 flex-1 truncate">
                {c.name}
                <span className="text-muted">{c.hidden ? ' · hidden' : c.linked_to ? ` → ${c.linked_to}` : ''}</span>
              </span>
              <button
                type="button"
                onClick={() => choose.mutate({ key: c.key, name: c.name, choice: 'clear' })}
                className="shrink-0 rounded-md px-2 py-1 text-xs text-accent hover:bg-surface-2"
              >
                {c.hidden ? 'Show again' : 'Unlink'}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** Which of the library's artists they are (search by name). */
function LinkDialog({ libraryId, artist, onClose }: { libraryId: number; artist: Missing; onClose: () => void }) {
  const [q, setQ] = useState(artist.name.split(/\s+/).slice(-1)[0] ?? '')
  const search = usePlaylistSearch(libraryId, q.trim())
  const choose = useChooseScrobbled()
  const found = search.data?.artists ?? []
  return (
    <Dialog
      title={`Link ${artist.name}`}
      subtitle="Which of your library’s artists are they? Their scrobbles will count as that artist’s."
      onClose={onClose}
      panelClassName="w-full max-w-md"
    >
      <div className="space-y-3">
        <input
          autoFocus
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Find an artist in your library"
          aria-label="Find an artist in your library"
          className={`w-full ${fieldClass}`}
        />
        {q.trim().length >= 2 && search.isPending ? (
          <Spinner small />
        ) : (
          <ul className="max-h-72 space-y-1 overflow-y-auto" aria-label="Artists in your library">
            {found.map((a) => (
              <li key={a.item_key}>
                <button
                  type="button"
                  disabled={choose.isPending}
                  onClick={() =>
                    choose.mutate(
                      { key: artist.key, name: artist.name, choice: 'link', library_id: libraryId, item_key: a.item_key },
                      { onSuccess: onClose },
                    )
                  }
                  className="w-full rounded-md px-2 py-1.5 text-left text-sm hover:bg-surface-2"
                >
                  {a.title}
                </button>
              </li>
            ))}
            {q.trim().length >= 2 && !found.length && <li className="text-sm text-muted">No artist by that name in your library.</li>}
          </ul>
        )}
        {choose.isError && <Notice tone="error">{errorMessage(choose.error)}</Notice>}
      </div>
    </Dialog>
  )
}
