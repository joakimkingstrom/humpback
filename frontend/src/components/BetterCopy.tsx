import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useBetterCopy, useBetterReleases, useGrabUpgrade, useSearchBetterCopy, type BetterCopy } from '../api/lidarr'
import { Dialog } from './Dialog'
import { ReleaseRow } from './LidarrDownload'
import { Tooltip } from './Tooltip'
import { Button, Notice, ProgressBar, Spinner } from './ui'

/** Why there's no quality upgrade to find (the album as Lidarr has it, or doesn't). */
const WHY_NOT: Record<Exclude<BetterCopy['state'], 'found'>, string> = {
  unknown: 'The files have no MusicBrainz tags, so Lidarr can’t tell which album this is.',
  absent: 'Lidarr doesn’t have this album. Quality upgrades are only for albums Lidarr has.',
  no_files: 'Lidarr has this album, but none of its files.',
  elsewhere: 'Lidarr’s files for this album are somewhere else, so an upgrade wouldn’t change what plays here.',
}

const DOWNLOADING: Record<BetterCopy['downloading'][number]['state'], string> = {
  queued: 'Waiting to download',
  downloading: 'Downloading',
  importing: 'Putting it in place of the old files',
  failed: 'The download failed',
}

const UPGRADE: Record<BetterCopy['upgrades'][number]['state'], string> = {
  waiting: 'On its way',
  importing: 'Going in place of the old files',
  done: 'In place',
  failed: 'Didn’t work',
}

/** An arrow up in a circle: a quality upgrade. */
function UpgradeIcon() {
  return (
    <svg viewBox="0 0 16 16" className="size-4" aria-hidden>
      <circle cx="8" cy="8" r="6.4" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <path
        d="M8 11V5.2M5.4 7.6 8 5l2.6 2.6"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}

/** The signal path panel's button for a quality upgrade (admins, with Lidarr). */
export function BetterCopyButton({ onClick }: { onClick: () => void }) {
  return (
    <Tooltip content="Quality upgrade through Lidarr">
      <Button variant="ghost" size="xs" onClick={onClick} aria-label="Quality upgrade">
        <UpgradeIcon />
      </Button>
    </Tooltip>
  )
}

/** A quality upgrade of the album through Lidarr: how good its copy is, what's downloading, the
 * copies chosen and how far they've got, and the better copies its indexers have, to choose one. */
export function BetterCopyDialog({
  libraryId,
  albumKey,
  album,
  artist,
  onClose,
}: {
  libraryId: number
  albumKey: number
  album: string
  artist: string | null
  onClose: () => void
}) {
  const [chosen, setChosen] = useState<string | null>(null)
  const copy = useBetterCopy(libraryId, albumKey, chosen !== null)
  const found = copy.data?.state === 'found'
  return (
    <Dialog title="Quality upgrade" subtitle={[album, artist].filter(Boolean).join(' · ')} onClose={onClose}>
      <div className="space-y-4 text-sm">
        {copy.isPending ? (
          <p className="flex items-center gap-2 text-muted">
            <Spinner small /> Asking Lidarr…
          </p>
        ) : copy.isError ? (
          <Notice tone="error">{errorMessage(copy.error)}</Notice>
        ) : !found ? (
          <Notice>{WHY_NOT[copy.data.state as Exclude<BetterCopy['state'], 'found'>]}</Notice>
        ) : (
          <>
            <Now copy={copy.data} />
            {copy.data.downloading.map((d) => (
              <div key={d.title} className="space-y-1.5 rounded-xl border border-border p-3">
                <p className={d.state === 'failed' ? 'text-danger' : ''}>
                  {DOWNLOADING[d.state]}
                  {d.quality ? ` · ${d.quality}` : ''}
                  {d.state === 'downloading' && d.progress !== null ? ` · ${Math.round(d.progress * 100)}%` : ''}
                </p>
                <p className="break-words text-xs text-muted">{d.title}</p>
                {d.state === 'downloading' && <ProgressBar label={`Downloading ${d.title}`} done={d.progress ?? 0} total={1} />}
              </div>
            ))}
            {copy.data.upgrades.map((u, n) => (
              <div key={`${n}-${u.title}`} className="space-y-1 rounded-xl border border-border p-3">
                <p className={u.state === 'failed' ? 'text-danger' : ''}>
                  {UPGRADE[u.state]}
                  {u.quality ? ` · ${u.quality}` : ''}
                </p>
                {u.note && <p className="text-muted">{u.note}</p>}
                <p className="break-words text-xs text-muted">{u.title}</p>
              </div>
            ))}
            {copy.data.wanted && <LetLidarrLook libraryId={libraryId} albumKey={albumKey} aim={copy.data.aim} />}
            <Better libraryId={libraryId} albumKey={albumKey} worst={copy.data.qualities[0] ?? null} chosen={chosen} onChosen={setChosen} />
          </>
        )}
      </div>
    </Dialog>
  )
}

function Now({ copy }: { copy: BetterCopy }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
      <dt className="text-muted">Lidarr has it as</dt>
      <dd>{copy.qualities.join(', ') || 'Unknown'}</dd>
      {copy.profile && (
        <>
          <dt className="text-muted">Its quality profile</dt>
          <dd>{copy.aim ? `${copy.profile}, aiming for ${copy.aim}` : copy.profile}</dd>
        </>
      )}
    </dl>
  )
}

function LetLidarrLook({ libraryId, albumKey, aim }: { libraryId: number; albumKey: number; aim: string | null }) {
  const search = useSearchBetterCopy(libraryId, albumKey)
  return (
    <div className="flex items-start gap-3 rounded-xl border border-border p-3">
      <p className="min-w-0 flex-1 text-muted">
        {search.isSuccess
          ? 'Lidarr is looking. It keeps the album monitored, so a better copy that turns up later comes too.'
          : `The files are below what the profile aims for${aim ? ` (${aim})` : ''}, so Lidarr can look by itself.`}
      </p>
      {!search.isSuccess && (
        <Button size="sm" busy={search.isPending} onClick={() => search.mutate()}>
          Let Lidarr look
        </Button>
      )}
      {search.isError && <Notice tone="error">{errorMessage(search.error)}</Notice>}
    </div>
  )
}

function Better({
  libraryId,
  albumKey,
  worst,
  chosen,
  onChosen,
}: {
  libraryId: number
  albumKey: number
  worst: string | null
  chosen: string | null
  onChosen: (guid: string) => void
}) {
  const [asked, setAsked] = useState(false)
  const releases = useBetterReleases(libraryId, albumKey, asked)
  const grab = useGrabUpgrade(libraryId, albumKey)
  if (!asked)
    return (
      <div className="flex items-start gap-3">
        <p className="min-w-0 flex-1 text-muted">
          See what Lidarr’s indexers have that’s better, and choose one. Asking them can take a minute.
        </p>
        <Button size="sm" variant="primary" onClick={() => setAsked(true)}>
          Find upgrades
        </Button>
      </div>
    )
  if (releases.isPending)
    return (
      <p className="flex items-center gap-2 text-muted">
        <Spinner small /> Asking Lidarr’s indexers (this can take a minute)…
      </p>
    )
  if (releases.isError) return <Notice tone="error">{errorMessage(releases.error)}</Notice>
  if (releases.data.length === 0) return <Notice>The indexers have nothing better than {worst ?? 'these files'} right now.</Notice>
  return (
    <div className="space-y-2">
      {chosen && <Notice>Sent to your download client. Once it’s downloaded, it goes in place of the old files.</Notice>}
      {releases.data.some((r) => !r.profile_takes) && (
        <p className="text-muted">
          Lidarr’s quality profile ranks some of these lower than {worst ?? 'the files'}. Choose one anyway, and Humpback has Lidarr put it
          in place once it’s downloaded. Lidarr then stops watching the album, so your choice isn’t swapped back.
        </p>
      )}
      {grab.isError && <Notice tone="error">{errorMessage(grab.error)}</Notice>}
      <ul className="max-h-[45dvh] divide-y divide-border overflow-y-auto rounded-xl border border-border" aria-label="Upgrades found">
        {releases.data.map((r, n) => (
          <ReleaseRow
            key={r.guid}
            release={r}
            reasons={false}
            primary={n === 0}
            busy={grab.isPending && grab.variables?.guid === r.guid}
            done={chosen === r.guid}
            onGrab={() =>
              grab.mutate(
                { guid: r.guid, indexer_id: r.indexer_id, title: r.title, quality: r.quality ?? 'Unknown' },
                { onSuccess: () => onChosen(r.guid) },
              )
            }
          />
        ))}
      </ul>
      <p className="text-xs text-muted">The best quality first, then the most seeders.</p>
    </div>
  )
}
