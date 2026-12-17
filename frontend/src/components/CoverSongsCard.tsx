import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useCoverSongsSettings, useSetCoverSongs } from '../api/coverSongs'
import { formatCount } from '../format'
import { Tooltip } from './Tooltip'
import { useCardEdit } from './cardEditing'
import { Button, Card, EditFields, Help, Notice, Spinner } from './ui'
import { ServiceUse } from './ServiceUse'

/** About how long a number of SecondHandSongs requests take: at the hour's pace, within the
 * day's. */
function takes(requests: number, c: { per_hour: number; per_day: number }, more = false): string {
  const hours = Math.ceil(requests / Math.max(1, Math.min(c.per_hour, c.per_day / 24)))
  const [n, unit] = hours < 48 ? [hours, 'hour'] : [Math.ceil(hours / 24), 'day']
  return `${formatCount(n)} ${more ? 'more ' : ''}${unit}${n === 1 ? '' : 's'}`
}

/** What's left on SecondHandSongs, and for the songs people have played or rated (done
 * first), as the estimate has it: the requests the artists so far cost, for those still to do. */
function timeLeft(c: {
  requests_left: number
  requests_left_played?: number
  requests_per_artist?: number | null
  per_hour: number
  per_day: number
}): string | null {
  if (c.requests_left <= 0) return null
  const all = takes(c.requests_left, c, true)
  const day = `at up to ${formatCount(c.per_day)} requests per day`
  const basis =
    c.requests_per_artist != null
      ? `, based on the ${c.requests_per_artist.toLocaleString(undefined, { maximumFractionDigits: 1 })} requests per artist so far`
      : ''
  const played = c.requests_left_played ?? 0
  const first = played > 0 && played < c.requests_left ? ` Tracks you’ve played or rated come first: about ${takes(played, c)}.` : ''
  return `About ${all} on SecondHandSongs, ${day}${basis}.${first}`
}

const SHS = 'https://secondhandsongs.com'

/** Cover songs (admins): turn the lookups on, choose SecondHandSongs and/or MusicBrainz, and
 * optionally give SecondHandSongs' API key. */
export function CoverSongsCard() {
  const current = useCoverSongsSettings()
  const save = useSetCoverSongs()
  const [key, setKey] = useState('')
  const [saved, setSaved] = useState(false)
  const edit = useCardEdit()
  // (Folded when it was on as the page opened: not as soon as it's turned on.)
  const [onAtFirst, setOnAtFirst] = useState<boolean | null>(null)
  if (current.data && onAtFirst === null) setOnAtFirst(current.data.enabled)
  const validKey = /^[A-Za-z0-9-]{20,64}$/.test(key.trim())
  if (current.isPending) return <Spinner />
  if (current.isError) return <Notice tone="error">{errorMessage(current.error)}</Notice>
  const c = current.data
  const settings = {
    enabled: c.enabled,
    secondhandsongs: c.secondhandsongs,
    musicbrainz: c.musicbrainz,
    song_versions: c.song_versions,
    remove_key: false,
  }
  const left = c.enabled && c.secondhandsongs ? timeLeft(c) : null
  return (
    <Card
      help="Finds which tracks in the libraries are covers, and of whose tracks. Track rows then say “Cover of …”, and server owners can write it into the files (Settings → Library). Tracks are looked up a few at a time, starting with those people play and rate."
      title="Cover tracks (SecondHandSongs)"
      editable={Boolean(onAtFirst) && c.enabled}
      edit={edit}
    >
      <div className="space-y-3 text-sm">
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={c.enabled}
            onChange={(e) => save.mutate({ ...settings, enabled: e.target.checked })}
          />
          <span className="font-medium">Look up covers</span>
        </label>
        <EditFields>
          <fieldset className="space-y-2 pl-6" disabled={!c.enabled}>
            <legend className="sr-only">Where</legend>
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={c.secondhandsongs}
                onChange={(e) => save.mutate({ ...settings, secondhandsongs: e.target.checked })}
              />
              <span>
                <Tooltip content="Knows the most covers. Track titles and artist names are sent to it, within its rate limits. Its terms require permission to use its data beyond private use.">
                  <a href={SHS} target="_blank" rel="noreferrer" className="font-medium text-accent underline">
                    SecondHandSongs
                  </a>
                </Tooltip>
              </span>
            </label>
            <label className="flex items-start gap-2 pl-6">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={c.song_versions}
                disabled={!c.secondhandsongs}
                onChange={(e) => save.mutate({ ...settings, song_versions: e.target.checked })}
              />
              <span>
                <span className="flex items-center gap-1">
                  <span className="font-medium">Use tracks’ other versions</span>
                  <Tooltip
                    content={
                      <>
                        For example, with three versions of “Hurt” in the library (Johnny Cash’s, Nine Inch Nails’ original, and
                        Sevendust’s), looking them all up takes four requests instead of eight: Johnny Cash’s list and his cover’s page, and
                        then the track’s page covers the other two.
                      </>
                    }
                  >
                    {/* A button, so clicking it doesn't tick the box. */}
                    <button
                      type="button"
                      aria-label="An example of the requests saved"
                      className="flex size-4 items-center justify-center rounded-full border border-current text-[10px] font-semibold leading-none text-muted hover:text-text"
                    >
                      i
                    </button>
                  </Tooltip>
                  <Help text="A track’s page on SecondHandSongs lists every version, so one more request covers the library’s other versions too. Only used when two or more are waiting, so it saves requests in libraries with several versions of tracks.">
                    {' '}
                  </Help>
                </span>
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={c.musicbrainz}
                onChange={(e) => save.mutate({ ...settings, musicbrainz: e.target.checked })}
              />
              <span>
                <span className="font-medium">
                  <Help text="For tracks SecondHandSongs doesn’t know (or all tracks, without it). Needs the recording’s MusicBrainz ID in the files (as Picard tags them) or in the library.">
                    MusicBrainz
                  </Help>
                </span>
              </span>
            </label>
          </fieldset>
        </EditFields>
        {c.songs > 0 && (
          <div className="space-y-1 text-xs text-muted">
            <p>
              {formatCount(c.checked)} of {formatCount(c.songs)} different tracks looked up, {formatCount(c.covers)} covers found
              {(c.by_versions ?? 0) > 0 &&
                `. ${formatCount(c.by_versions ?? 0)} of the tracks were found through another version of the same track`}
              .{left && ` ${left}`}
            </p>
            <p>Each track counts once, however many albums it’s on. Tracks by Various Artists, or with no artist, aren’t counted.</p>
          </div>
        )}
        {c.secondhandsongs && (
          <EditFields className="space-y-3">
            <form
              className="flex flex-wrap items-end gap-2 border-t border-border pt-3"
              onSubmit={(e) => {
                e.preventDefault()
                if (validKey)
                  save.mutate(
                    { ...settings, api_key: key.trim() },
                    {
                      onSuccess: () => {
                        setKey('')
                        setSaved(true)
                        edit.fold()
                      },
                    },
                  )
              }}
            >
              <label className="min-w-0 flex-1">
                <span className="mb-1 block font-medium">
                  SecondHandSongs API key <span className="font-normal text-muted">(optional: higher limits)</span>
                </span>
                <input
                  type="password"
                  value={key}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={c.api_key ? 'A key is saved' : ''}
                  onChange={(e) => {
                    setSaved(false)
                    setKey(e.target.value)
                  }}
                  className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 font-mono text-sm"
                />
              </label>
              <Button type="submit" variant="primary" disabled={!validKey} busy={save.isPending && Boolean(save.variables?.api_key)}>
                Check and save
              </Button>
              {c.api_key && (
                <Button
                  variant="ghost"
                  busy={save.isPending && Boolean(save.variables?.remove_key)}
                  onClick={() => save.mutate({ ...settings, remove_key: true })}
                >
                  Remove
                </Button>
              )}
            </form>
            <p className="text-xs text-muted">
              Request a key from SecondHandSongs (see{' '}
              <a href={`${SHS}/page/API/Access`} target="_blank" rel="noreferrer" className="text-accent underline">
                API access
              </a>
              ).
            </p>
          </EditFields>
        )}
        {saved && <Notice>Saved. SecondHandSongs accepted the key.</Notice>}
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        <ServiceUse service="secondhandsongs" />
      </div>
    </Card>
  )
}
