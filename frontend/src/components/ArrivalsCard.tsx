import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useArrivals, useArrivalsChecked } from '../api/files'
import { formatCount, formatRelative } from '../format'
import { iconButton } from './looks'
import { Tooltip } from './Tooltip'
import { Card, Notice } from './ui'

const CHECKED = 'M20 6 9 17l-5-5'

const FOUND_BY: Record<string, string> = {
  lidarr: 'Lidarr’s release',
  tags: 'The release ID in the files',
  sound: 'Identified by sound',
  search: 'Found by searching',
}

/** Edit → Tags: what arrived in the folders whose arrivals are tagged and wasn't tagged by
 * itself, album by album, each to look at on its page and mark checked. Shown only when a
 * folder has Tag new arrivals on. */
export function ArrivalsCard({ libraryId }: { libraryId: number }) {
  const arrivals = useArrivals(libraryId)
  const checked = useArrivalsChecked(libraryId)
  const data = arrivals.data
  if (!data || data.folders === 0) return null
  const counts = [
    data.tagged > 0 && `${formatCount(data.tagged)} ${data.tagged === 1 ? 'file' : 'files'} tagged by themselves in the last 30 days`,
    data.waiting > 0 && `${formatCount(data.waiting)} waiting`,
  ].filter(Boolean)
  return (
    <Card
      title={data.check.length > 0 ? `New arrivals to check (${formatCount(data.check.length)})` : 'New arrivals'}
      help="Files that arrive in a folder with Tag new arrivals on get their MusicBrainz release’s tags when it’s a clear match. These weren’t: open the album to choose its release, then mark it checked."
    >
      <div className="space-y-3 text-sm">
        {counts.length > 0 && <p className="text-muted">{counts.join(' · ')}.</p>}
        {data.check.length === 0 ? (
          <p className="text-muted">Nothing to check.</p>
        ) : (
          <ul className="divide-y divide-border">
            {data.check.map((a) => (
              <li key={a.ids[0]} className="flex items-start gap-3 py-2">
                <div className="min-w-0 flex-1 space-y-0.5">
                  {a.album_key !== null ? (
                    <Link to={`/library/albums/${a.album_key}`} className="block truncate font-medium hover:underline">
                      {a.artist && <span className="font-normal text-muted">{a.artist} ·</span>}
                      {a.artist && ' '}
                      {a.title}
                    </Link>
                  ) : (
                    <span className="block truncate font-medium">{a.title}</span>
                  )}
                  <p className="text-xs text-muted">
                    {formatCount(a.files)} {a.files === 1 ? 'file' : 'files'} in {a.folder} · {formatRelative(a.found_at)}
                  </p>
                  {a.note && <p className="text-xs text-warn">{a.note}</p>}
                  {a.release_id && (
                    <p className="text-xs text-muted">
                      {FOUND_BY[a.source ?? ''] ?? 'The likeliest release'}:{' '}
                      <a
                        href={`https://musicbrainz.org/release/${a.release_id}`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-accent hover:underline"
                      >
                        on MusicBrainz
                      </a>
                    </p>
                  )}
                </div>
                <Tooltip content="Mark as checked">
                  <button
                    type="button"
                    aria-label={`Mark as checked: ${a.title}`}
                    className={iconButton}
                    disabled={checked.isPending}
                    onClick={() => checked.mutate(a.ids)}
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
                      <path d={CHECKED} />
                    </svg>
                  </button>
                </Tooltip>
              </li>
            ))}
          </ul>
        )}
        {checked.isError && <Notice tone="error">{errorMessage(checked.error)}</Notice>}
      </div>
    </Card>
  )
}
