import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useSetTagWriting, useTagWriting, useWriteNow, type TagWriting } from '../api/files'
import { formatCount, formatRelative } from '../format'
import { fieldLabel } from '../tags'
import { Dialog } from './Dialog'
import { Segmented } from './Segmented'
import { Select } from './Select'
import { Button, Card, Notice, Spinner } from './ui'

type When = TagWriting['when']
type Mode = 'off' | 'fill' | 'overwrite'

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const HOURS = Array.from({ length: 24 }, (_, h) => ({ value: String(h), label: `${String(h).padStart(2, '0')}:00` }))
const MODES: Record<Mode, string> = { off: 'Off', fill: 'Fill empty', overwrite: 'Overwrite' }
/** The chosen album covers, embedded in the files: a picture, not a tag. */
const PICTURE = 'picture'
const label = (field: string) => (field === PICTURE ? 'Album covers you chose' : fieldLabel(field))
const tips = (field: string): Record<Mode, string> =>
  field === PICTURE
    ? {
        off: 'Not written by itself',
        fill: 'Embedded in the album’s files that have no cover',
        overwrite: 'Embedded in all the album’s files, replacing the cover they have',
      }
    : {
        off: 'Not written by itself',
        fill: 'Written into files whose tag is empty',
        overwrite: 'Written into every file, over what its tag says',
      }
/** This browser's time zone: the schedule's hour is in it. */
const here = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'

const HISTORY = (
  <Link to="/library/edit/tags/history" className="underline">
    the history
  </Link>
)

/**
 * Settings → Metadata → Writing to the files (server owners): when what the library knows
 * (what's taken in, covers' original artists, your ratings) is written into the music files
 * by itself, and field by field whether it fills empty tags only or writes over them too.
 */
export function TagWritingCard({ libraryId }: { libraryId: number }) {
  const found = useTagWriting(libraryId)
  const set = useSetTagWriting(libraryId)
  const now = useWriteNow(libraryId)
  const [asking, setAsking] = useState(false)
  if (found.isPending) return null
  if (found.isError) return null // (not the owner)
  const w = found.data
  const modeOf = (field: string): Mode => w.fields[field] ?? 'off'
  const setMode = (field: string, mode: Mode) => {
    const fields = { ...w.fields }
    if (mode === 'off') delete fields[field]
    else fields[field] = mode
    set.mutate({ fields })
  }
  const chosen = w.can.filter((f) => modeOf(f) !== 'off')
  return (
    <Card title="Writing to the files">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          What Humpback knows that your files’ tags don’t say, written into them: what’s ingested above, the original artists of covers,
          your ratings, and the album covers you chose. Every write is an edit in {HISTORY}, and can be undone there.
        </p>
        {!w.tag_editing && (
          <Notice tone="warn">
            Changing files is off, so nothing is written. Allow it on{' '}
            <Link to="/settings/common/library/folders" className="underline">
              Settings → Library → Folders
            </Link>
            .
          </Notice>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <Segmented<When>
            label="When"
            prefix="When"
            value={w.when}
            onChange={(when) => set.mutate(when === 'schedule' ? { when, tz: here() } : { when })}
            options={[
              ['demand', 'When I ask'],
              ['after', 'After scans and lookups'],
              ['schedule', 'On a schedule'],
            ]}
            tips={{
              demand: 'Only with “Write now” here, or the tag editor’s “Fill in from the library”',
              after: 'Whenever a scan of the music folders or new lookups bring something to write',
              schedule: 'Once a day or a week, at an hour of your choosing',
            }}
          />
          {set.isPending && <Spinner small />}
        </div>
        {w.when === 'schedule' && (
          <div className="flex flex-wrap items-center gap-2">
            <Select<'day' | 'week'>
              size="sm"
              label="How often"
              value={w.every}
              options={[
                { value: 'day', label: 'Every day' },
                { value: 'week', label: 'Every week' },
              ]}
              onChange={(every) => set.mutate({ every, tz: here() })}
            />
            {w.every === 'week' && (
              <Select
                size="sm"
                label="On"
                value={String(w.weekday)}
                options={WEEKDAYS.map((d, i) => ({ value: String(i), label: `on ${d}` }))}
                onChange={(d) => set.mutate({ weekday: Number(d), tz: here() })}
              />
            )}
            <Select
              size="sm"
              label="At"
              value={String(w.hour)}
              options={HOURS.map((h) => ({ ...h, label: `at ${h.label}` }))}
              onChange={(h) => set.mutate({ hour: Number(h), tz: here() })}
            />
            <span className="text-xs text-muted">({w.tz.replace(/_/g, ' ')} time)</span>
          </div>
        )}

        <ul className="divide-y divide-border">
          {w.can.map((field) => (
            <li key={field} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2">
              <span className="min-w-0 flex-1 font-medium">{label(field)}</span>
              <Segmented<Mode>
                size="sm"
                label={label(field)}
                value={modeOf(field)}
                onChange={(mode) => setMode(field, mode)}
                options={(Object.keys(MODES) as Mode[]).map((m) => [m, MODES[m]])}
                tips={tips(field)}
              />
            </li>
          ))}
        </ul>
        <p className="text-xs text-muted">
          Titles, names, track numbers and MusicBrainz IDs say which track a file is: they’re never written by themselves. The tag editor’s
          “Fill in from the library” offers them, for the files you choose. Ratings written are those of whoever chose these settings last.
        </p>

        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={!w.tag_editing || chosen.length === 0 || now.isPending} onClick={() => setAsking(true)}>
            Write now
          </Button>
          {now.isSuccess ? (
            <span className="text-muted">Being worked out: it shows in {HISTORY} once it’s ready.</span>
          ) : (
            w.last && (
              <span className="text-muted">
                Last {formatRelative(w.last.at)}:{' '}
                {w.last.changes ? `${formatCount(w.last.changes)} ${w.last.changes === 1 ? 'tag' : 'tags'} written` : 'nothing to write'}
              </span>
            )
          )}
        </div>
        {(set.isError || now.isError) && <Notice tone="error">{errorMessage(set.error ?? now.error)}</Notice>}
      </div>
      {asking && (
        <Dialog title="Write what the library knows now?" onClose={() => setAsking(false)}>
          <div className="space-y-4 text-sm">
            <ul className="list-disc space-y-1 pl-5">
              {chosen.map((f) => (
                <li key={f}>
                  {label(f)}:{' '}
                  <span className="text-muted">
                    {f === PICTURE
                      ? modeOf(f) === 'fill'
                        ? 'into files with no cover'
                        : 'into every file of the album, over its cover'
                      : modeOf(f) === 'fill'
                        ? 'into empty tags'
                        : 'into every file, over what’s there'}
                  </span>
                </li>
              ))}
            </ul>
            <p className="text-muted">Only files in folders that may be changed. It’s one edit in the history, and can be undone.</p>
            <div className="flex gap-2">
              <Button
                variant="primary"
                onClick={() => {
                  setAsking(false)
                  now.mutate()
                }}
              >
                Write
              </Button>
              <Button variant="ghost" onClick={() => setAsking(false)}>
                Cancel
              </Button>
            </div>
          </div>
        </Dialog>
      )}
    </Card>
  )
}
