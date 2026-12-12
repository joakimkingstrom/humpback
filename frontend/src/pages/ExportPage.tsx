import { useServers } from '../api/hooks'
import { Card, Spinner } from '../components/ui'
import { buttonClass } from '../components/looks'

const linkButton = buttonClass()

export function LibraryExportCard() {
  const servers = useServers()
  if (servers.isPending) return <Spinner />
  const withLibrary = (servers.data ?? []).filter((s) => s.music_section_keys.length > 0)
  return (
    <Card title="Library, with your ratings and plays">
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Every track with its album and artist, your rating, and play count. The JSON file also has artists and albums with their genres
          and your ratings.
        </p>
        {withLibrary.length === 0 ? (
          <p className="text-muted">Connect a server with a music library first.</p>
        ) : (
          <ul className="space-y-3">
            {withLibrary.map((s) => (
              <li key={s.id} className="space-y-1.5">
                {withLibrary.length > 1 && <p className="font-medium">{s.name}</p>}
                <div className="flex flex-wrap gap-2">
                  <a className={linkButton} href={`/api/libraries/${s.id}/export/tracks.csv`} download>
                    Songs (CSV)
                  </a>
                  <a className={linkButton} href={`/api/libraries/${s.id}/export/library.json`} download>
                    Full library (JSON)
                  </a>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  )
}

export function HistoryExportCard() {
  return (
    <Card title="Export">
      <div className="space-y-3 text-sm">
        <a className={linkButton} href="/api/listens/export.jsonl" download>
          Download all listens
        </a>
        <p className="text-xs text-muted">One file in ListenBrainz's format (JSON lines), oldest first, with each play once.</p>
      </div>
    </Card>
  )
}
