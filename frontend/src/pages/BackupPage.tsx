import { useState, type ReactNode } from 'react'
import { underWay, useBackups, useBackupSizes, useDeleteBackup, useMakeBackup, type Backup } from '../api/backups'
import { errorMessage } from '../api/client'
import { useConfirm } from '../components/Confirm'
import { BinIcon } from '../components/GigRow'
import { DownloadIcon } from '../components/LidarrDownload'
import { iconButton } from '../components/looks'
import { Select } from '../components/Select'
import { SwitchRow } from '../components/Switch'
import { Tooltip } from '../components/Tooltip'
import { Button, Card, Columns, Notice, ProgressBar, Spinner } from '../components/ui'
import { formatBytes, formatDate, formatTime } from '../format'

/** Where one goes when it isn't to a music folder. */
const DOWNLOAD = ''
const STEPS = { database: 'Copying the database', files: 'Copying files', check: 'Checking the backup' }

function Command({ children }: { children: ReactNode }) {
  return <code className="block overflow-x-auto whitespace-pre rounded-lg bg-surface-2 px-3 py-2 text-xs">{children}</code>
}

function MakeCard({ folders, busy }: { folders: { path: string; name: string }[]; busy: boolean }) {
  const sizes = useBackupSizes()
  const make = useMakeBackup()
  const [folder, setFolder] = useState(DOWNLOAD)
  const [covers, setCovers] = useState(true)
  const s = sizes.data
  return (
    <Card title="Make a backup">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          One file with the database (ratings, scrobbles, playlists, accounts, and settings), and the pictures and fonts kept on the server.
        </p>
        <div className="space-y-1">
          <span id="backup-where" className="block font-medium">
            Where to
          </span>
          <Select
            labelledBy="backup-where"
            value={folder}
            onChange={setFolder}
            options={[
              { value: DOWNLOAD, label: 'Download' },
              ...folders.map((f) => ({ value: f.path, label: folders.length > 1 ? `Music folder: ${f.name}` : 'Music folder' })),
            ]}
          />
          <p className="text-xs text-muted">
            {folder === DOWNLOAD ? 'Kept here for a day, to download.' : `Kept in ${folder}/.humpback-backup until you delete it.`}
          </p>
        </div>
        <SwitchRow
          label="Large album covers"
          help="Without them, the backup is smaller. After a restore, albums show their small covers until your music folders are read again. Covers you’ve chosen yourself are always included."
          note={s && `${formatBytes(s.covers)}`}
          on={covers}
          onChange={setCovers}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="primary"
            busy={make.isPending}
            disabled={busy}
            onClick={() => make.mutate({ folder: folder === DOWNLOAD ? null : folder, covers })}
          >
            Make a backup
          </Button>
          {s && <span className="text-muted">About {formatBytes(s.database + s.files - (covers ? 0 : s.covers))}</span>}
        </div>
        {make.isError && <Notice tone="error">{errorMessage(make.error)}</Notice>}
        <Notice tone="warn">
          Keep the file private: it holds everyone’s history and accounts. Your music isn’t in it, and neither is <code>.env</code>. Keep a
          copy of <code>APP_SECRET_KEY</code> from <code>.env</code> somewhere else: a full restore needs it.
        </Notice>
      </div>
    </Card>
  )
}

function BackupRow({ b, onDelete, deleting }: { b: Backup; onDelete: () => void; deleting: boolean }) {
  const making = b.status === 'queued' || b.status === 'running'
  const facts = [
    b.size !== null && formatBytes(b.size),
    !b.covers && 'without large covers',
    b.kept_until && `kept until ${formatDate(b.kept_until)}, ${formatTime(b.kept_until)}`,
  ].filter(Boolean)
  return (
    <li className="space-y-1.5 py-3 first:pt-0 last:pb-0">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="font-medium">
            {formatDate(b.created_at)}, {formatTime(b.created_at)}
          </p>
          {b.status === 'done' && <p className="break-all text-xs text-muted">{b.folder ? `${b.folder}/${b.name}` : b.name}</p>}
          {facts.length > 0 && <p className="text-xs text-muted">{facts.join(' · ')}</p>}
          {b.status === 'queued' && <p className="text-xs text-muted">Waiting to start</p>}
          {b.status === 'running' && <p className="text-xs text-muted">{STEPS[b.step ?? 'database']}</p>}
          {b.status === 'deleting' && <p className="text-xs text-muted">Deleting</p>}
        </div>
        {b.status === 'done' && !b.folder && (
          <Tooltip content="Download">
            <a className={`block ${iconButton}`} href={`/api/admin/backups/${b.id}/download`} download aria-label="Download">
              <DownloadIcon />
            </a>
          </Tooltip>
        )}
        {b.status !== 'deleting' && (
          <Tooltip content={making ? 'Stop' : 'Delete'}>
            <button type="button" className={iconButton} aria-label={making ? 'Stop' : 'Delete'} disabled={deleting} onClick={onDelete}>
              <BinIcon />
            </button>
          </Tooltip>
        )}
      </div>
      {b.status === 'running' && <ProgressBar label={STEPS[b.step ?? 'database']} done={b.done} total={b.total} />}
      {b.error && <Notice tone="error">{b.error}</Notice>}
    </li>
  )
}

/** Settings → Backup: make a backup, to download or in a music folder; those there are; and
 * how to put one back (a command, as Humpback has to be stopped for it). */
export function BackupPage() {
  const list = useBackups()
  const remove = useDeleteBackup()
  const [ask, dialog] = useConfirm()
  if (list.isPending) return <Spinner />
  if (list.isError) return <Notice tone="error">{errorMessage(list.error)}</Notice>
  const { backups, folders } = list.data
  const onDelete = (b: Backup) => {
    if (b.status !== 'done') return remove.mutate(b.id)
    ask({
      title: 'Delete this backup?',
      body: `The file is deleted from ${b.folder ?? 'the server'}.`,
      yes: 'Delete',
      danger: true,
      then: () => remove.mutate(b.id),
    })
  }
  return (
    <>
      <Columns
        left={<MakeCard folders={folders} busy={backups.some((b) => b.status !== 'deleting' && underWay(b))} />}
        right={
          <>
            <Card title="Backups">
              {backups.length === 0 ? (
                <p className="text-sm text-muted">None yet.</p>
              ) : (
                <ul className="divide-y divide-border text-sm">
                  {backups.map((b) => (
                    <BackupRow key={b.id} b={b} onDelete={() => onDelete(b)} deleting={remove.isPending && remove.variables === b.id} />
                  ))}
                </ul>
              )}
              {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
            </Card>
            <Card title="Restore a backup" help="Everything on the server is replaced by what’s in the backup. Music files aren’t changed.">
              <div className="space-y-3 text-sm">
                <p>In the folder with your compose file, stop the server, restore the file, and start again:</p>
                <Command>
                  {`docker compose stop frontend worker echo
docker compose run --rm worker \\
  humpback restore ${folders[0]?.path ?? '/music'}/.humpback-backup/FILE
docker compose up -d`}
                </Command>
                <p>For a file you’ve downloaded, put it in that folder, and use this as the second step:</p>
                <Command>{'docker compose run --rm -v "$PWD":/backup:ro worker \\\n  humpback restore /backup/FILE'}</Command>
              </div>
            </Card>
          </>
        }
      />
      {dialog}
    </>
  )
}
