import { useState, type ReactNode } from 'react'
import {
  underWay,
  useBackups,
  useBackupSizes,
  useDeleteBackup,
  useMakeBackup,
  useSetBackupSchedule,
  type Backup,
  type BackupSchedule,
} from '../api/backups'
import { errorMessage } from '../api/client'
import { useConfirm } from '../components/Confirm'
import { BinIcon } from '../components/GigRow'
import { DownloadIcon } from '../components/LidarrDownload'
import { iconButton } from '../components/looks'
import { SchedulePicker } from '../components/SchedulePicker'
import { Select } from '../components/Select'
import { Switch, SwitchRow } from '../components/Switch'
import { Tooltip } from '../components/Tooltip'
import { Button, Card, Columns, Notice, ProgressBar, Spinner } from '../components/ui'
import { formatBytes, formatDate, formatTime } from '../format'
import { here } from '../timeZone'

/** Where one goes when it isn't to a music folder. */
const DOWNLOAD = ''
const STEPS = {
  database: 'Copying the database',
  files: 'Copying files',
  sonic: 'Copying the sonic analysis',
  check: 'Checking the backup',
}
/** How many scheduled ones can be kept. */
const KEEP = [1, 2, 3, 4, 6, 8, 12, 14, 30]

type Folder = { path: string; name: string }
type Parts = { covers: boolean; sonic: boolean }

const folderOptions = (folders: Folder[]) =>
  folders.map((f) => ({ value: f.path, label: folders.length > 1 ? `Music folder: ${f.name}` : 'Music folder' }))

/** What can be left out of a backup, with its size. */
function PartSwitches({ covers, sonic, onChange }: Parts & { onChange: (change: Partial<Parts>) => void }) {
  const s = useBackupSizes().data
  return (
    <div className="space-y-3">
      <SwitchRow
        label="Large album covers"
        help="Without them, the backup is smaller. After a restore, albums show their small covers until your music folders are read again. Covers you’ve chosen yourself are always included."
        note={s && formatBytes(s.covers)}
        on={covers}
        onChange={(on) => onChange({ covers: on })}
      />
      <SwitchRow
        label="Sonic analysis"
        help="What the analyser has found in every track. Without it, a restored server has to analyse your music again, which can take days for a large library."
        note={s && (s.sonic === null ? 'No results yet' : `Up to ${formatBytes(s.sonic)}`)}
        on={sonic}
        disabled={!sonic && s?.sonic == null}
        onChange={(on) => onChange({ sonic: on })}
      />
    </div>
  )
}

function Command({ children }: { children: ReactNode }) {
  return <code className="block overflow-x-auto whitespace-pre rounded-lg bg-surface-2 px-3 py-2 text-xs">{children}</code>
}

function MakeCard({ folders, busy }: { folders: Folder[]; busy: boolean }) {
  const sizes = useBackupSizes()
  const make = useMakeBackup()
  const [folder, setFolder] = useState(DOWNLOAD)
  const [parts, setParts] = useState<Parts>({ covers: true, sonic: false })
  const s = sizes.data
  return (
    <Card title="Create a backup">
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
            options={[{ value: DOWNLOAD, label: 'Download' }, ...folderOptions(folders)]}
          />
          <p className="text-xs text-muted">
            {folder === DOWNLOAD ? 'Kept here for a day, to download.' : `Kept in ${folder}/.humpback-backup until you delete it.`}
          </p>
        </div>
        <PartSwitches {...parts} onChange={(change) => setParts((now) => ({ ...now, ...change }))} />
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="primary"
            busy={make.isPending}
            disabled={busy}
            onClick={() => make.mutate({ folder: folder === DOWNLOAD ? null : folder, ...parts })}
          >
            Create backup
          </Button>
          {s && (
            <span className="text-muted">
              About {formatBytes(s.database + s.files - (parts.covers ? 0 : s.covers) + (parts.sonic ? (s.sonic ?? 0) : 0))}
            </span>
          )}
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

function ScheduleCard({ schedule: s, folders }: { schedule: BackupSchedule; folders: Folder[] }) {
  const set = useSetBackupSchedule()
  const folder = s.folder ?? folders[0]?.path ?? null
  const change = (part: Partial<BackupSchedule>) => set.mutate({ ...s, folder, ...part })
  return (
    <Card
      title="Back up on a schedule"
      help="Backups are kept in .humpback-backup in your music folder. Pictures and the sonic analysis are kept once for all of them, so a new backup only adds what has changed. To copy one somewhere else, copy the whole folder. Older scheduled ones are deleted once a new one is made, and never the ones you make yourself. You’re told if one fails."
      action={
        <Switch
          label="Back up on a schedule"
          on={s.on}
          disabled={folder === null}
          onChange={(on) => change(on ? { on, tz: here() } : { on })}
        />
      }
    >
      <div className="space-y-4 text-sm">
        {folder === null ? (
          <p className="text-muted">Add a music folder first: that’s where they’re kept.</p>
        ) : (
          <>
            <SchedulePicker every={s.every} weekday={s.weekday} hour={s.hour} tz={s.tz} onChange={change} />
            <div className="flex flex-wrap items-center gap-2">
              {folders.length > 1 && (
                <Select
                  size="sm"
                  label="Where to"
                  value={folder}
                  options={folderOptions(folders)}
                  onChange={(f) => change({ folder: f })}
                />
              )}
              <Select
                size="sm"
                label="How many to keep"
                value={s.keep}
                options={[...new Set([...KEEP, s.keep])]
                  .sort((a, b) => a - b)
                  .map((n) => ({ value: n, label: n === 1 ? 'Keep the latest' : `Keep the latest ${n}` }))}
                onChange={(keep) => change({ keep })}
              />
            </div>
            <PartSwitches covers={s.covers} sonic={s.sonic} onChange={change} />
          </>
        )}
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}

function BackupRow({ b, onDelete, deleting }: { b: Backup; onDelete: () => void; deleting: boolean }) {
  const making = b.status === 'queued' || b.status === 'running'
  const facts = [
    b.size !== null && (b.scheduled ? `${formatBytes(b.size)} added` : formatBytes(b.size)),
    b.scheduled && 'scheduled',
    !b.covers && 'without large covers',
    b.sonic && 'with the sonic analysis',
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
  const { backups, folders, schedule } = list.data
  const onDelete = (b: Backup) => {
    if (b.status !== 'done') return remove.mutate(b.id)
    ask({
      title: 'Delete this backup?',
      body: b.scheduled
        ? `It’s deleted from ${b.folder ?? 'the server'}, with the files no other backup needs.`
        : `The file is deleted from ${b.folder ?? 'the server'}.`,
      yes: 'Delete',
      danger: true,
      then: () => remove.mutate(b.id),
    })
  }
  return (
    <>
      <Columns
        left={
          <>
            <MakeCard folders={folders} busy={backups.some((b) => b.status !== 'deleting' && underWay(b))} />
            <ScheduleCard schedule={schedule} folders={folders} />
          </>
        }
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
                  {`docker compose stop frontend worker echo sonic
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
