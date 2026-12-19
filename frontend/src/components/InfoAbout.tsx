import type { ReactNode } from 'react'
import type { Schemas } from '../api/client'
import { useLinerNotes, useMbCredits, type Credit, type LinerFile, type LinerNotes, type MbCredits } from '../api/info'
import { formatBytes, formatCount, formatCountInText, formatDate, formatDuration } from '../format'
import { infoLink as link } from './looks'
import { CutText } from './Tooltip'
import { TrackSound } from './TrackSound'
import { Spinner } from './ui'

type Album = Schemas['AlbumDetail']
type Track = Album['tracks'][number]

const heading = 'mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted'

/**
 * The Info tab: what the liner notes would say (credits, who played what, the release), the
 * sound analysis and the file; for an album, its release, its sound across its tracks, and
 * every track with who wrote it (click one to see it). From the files' tags, and MusicBrainz's
 * credits for the release the tags name (asked after, as it's slower).
 */
export function InfoAbout({
  libraryId,
  album,
  track,
  onTrack,
  onAlbum,
  onArtist,
}: {
  libraryId: number
  album: Album
  track: Track | null
  onTrack: (key: number) => void
  onAlbum?: () => void
  onArtist?: () => void
}) {
  const liner = useLinerNotes(libraryId, album.item_key)
  const mb = useMbCredits(libraryId, album.item_key)
  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-6 pt-5 text-sm">
      {liner.isPending ? (
        <Spinner />
      ) : track ? (
        <TrackAbout libraryId={libraryId} album={album} track={track} liner={liner.data} mb={mb} onAlbum={onAlbum} onArtist={onArtist} />
      ) : (
        <AlbumAbout album={album} liner={liner.data} mb={mb} onTrack={onTrack} onArtist={onArtist} />
      )}
    </div>
  )
}

type Mb = { data?: MbCredits; isPending: boolean; isError: boolean }

/** Credits by role: the file's, then MusicBrainz's for what they add (each name once). */
function merged(...lists: Credit[][]): Credit[] {
  const out: Credit[] = []
  for (const list of lists)
    for (const c of list) {
      const same = out.find((o) => o.role === c.role)
      if (!same) out.push({ role: c.role, names: [...c.names] })
      else for (const n of c.names) if (!same.names.some((m) => m.toLowerCase() === n.toLowerCase())) same.names.push(n)
    }
  return out
}

export function Rows({ rows }: { rows: [string, ReactNode][] }) {
  const shown = rows.filter(([, v]) => v !== null && v !== undefined && v !== '' && v !== false)
  if (!shown.length) return null
  return (
    <dl className="grid grid-cols-[minmax(96px,max-content)_1fr] gap-x-4 gap-y-1.5">
      {shown.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd className="min-w-0 break-words">{v}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="mb-6">
      <h3 className={heading}>{title}</h3>
      {children}
    </section>
  )
}

/** MusicBrainz still being asked, or not to be reached. */
function MbStatus({ mb }: { mb: Mb }) {
  if (mb.isPending)
    return (
      <p className="mt-2 flex items-center gap-2 text-xs text-muted" role="status">
        <Spinner small /> Asking MusicBrainz for more credits…
      </p>
    )
  if (mb.isError) return <p className="mt-2 text-xs text-muted">MusicBrainz couldn’t be asked for more credits just now.</p>
  return null
}

const FORMATS: Record<string, string> = { vorbis: 'Ogg Vorbis', opus: 'Opus', alac: 'ALAC', aac: 'AAC', mp3: 'MP3', flac: 'FLAC' }

/** "FLAC, 24-bit, 96 kHz, stereo". */
function fileFormat(f: Pick<LinerFile, 'codec' | 'format' | 'bits' | 'sample_rate' | 'channels'>, withChannels = true): string {
  const kind = f.codec ?? f.format
  const channels = f.channels === 1 ? 'mono' : f.channels === 2 ? 'stereo' : f.channels ? `${f.channels} channels` : null
  return [
    kind ? (FORMATS[kind.toLowerCase()] ?? kind.toUpperCase()) : null,
    f.bits ? `${f.bits}-bit` : null,
    f.sample_rate ? `${(f.sample_rate / 1000).toLocaleString(undefined, { maximumFractionDigits: 1 })} kHz` : null,
    withChannels ? channels : null,
  ]
    .filter(Boolean)
    .join(', ')
}

const released = (album: Album, liner?: LinerNotes) =>
  album.released ? formatDate(album.released) : (liner?.release.date ?? (album.year ? String(album.year) : null))

function TrackAbout({
  libraryId,
  album,
  track,
  liner,
  mb,
  onAlbum,
  onArtist,
}: {
  libraryId: number
  album: Album
  track: Track
  liner?: LinerNotes
  mb: Mb
  onAlbum?: () => void
  onArtist?: () => void
}) {
  const mine = liner?.tracks.find((t) => t.item_key === track.item_key)
  const theirs = mb.data?.tracks.find((t) => t.item_key === track.item_key)
  const credits = merged(mine?.credits ?? [], theirs?.credits ?? [])
  const discs = Math.max(1, ...album.tracks.map((t) => t.disc ?? 1))
  const onDisc = album.tracks.filter((t) => (t.disc ?? 1) === (track.disc ?? 1)).length
  const artist = track.original_title ?? album.artist_title
  const release = liner?.release
  const file = mine?.file
  const fromMb = Boolean(theirs && (theirs.credits.length || theirs.played_by.length))
  return (
    <>
      <div className="grid gap-x-7 md:grid-cols-2">
        <Section title="Credits">
          <Rows
            rows={[
              [
                'Artist',
                artist && onArtist && !track.original_title ? (
                  <button type="button" onClick={onArtist} className={link}>
                    {artist}
                  </button>
                ) : (
                  artist
                ),
              ],
              [
                'Album',
                <>
                  {onAlbum ? (
                    <button type="button" onClick={onAlbum} className={link}>
                      {album.title}
                    </button>
                  ) : (
                    album.title
                  )}
                  {album.year ? ` (${album.year})` : ''}
                </>,
              ],
              [
                'Track',
                track.number
                  ? `${track.number} of ${onDisc}${discs > 1 || track.disc ? `, disc ${track.disc ?? 1} of ${discs}` : ''}`
                  : null,
              ],
              ...credits.map((c): [string, ReactNode] => [c.role, c.names.join(', ')]),
              ['Recorded at', theirs?.recorded_at.join('; ')],
            ]}
          />
          <MbStatus mb={mb} />
        </Section>
        {theirs && theirs.played_by.length > 0 && (
          <Section title="Played by">
            <Rows rows={theirs.played_by.map((c): [string, ReactNode] => [c.role, c.names.join(', ')])} />
          </Section>
        )}
      </div>
      <Section title="Release details">
        <Rows
          rows={[
            ['Label', [release?.label, release?.catalog_number].filter(Boolean).join(' · ')],
            ['Released', released(album, liner)],
            ['Original release', release?.original_date && release.original_date !== release.date ? release.original_date : null],
            ['Barcode', release?.barcode],
            ['ISRC', mine?.isrc ?? theirs?.isrcs[0]],
          ]}
        />
      </Section>
      <div className="mb-6">
        <TrackSound libraryId={libraryId} itemKey={track.item_key} title="Sound analysis" />
      </div>
      {file && (
        <Section title="The file">
          <Rows
            rows={[
              ['Format', fileFormat(file)],
              ['Length', formatDuration(file.duration_ms ?? track.duration_ms)],
              ['Size', [formatBytes(file.size), file.bitrate ? `${formatCount(file.bitrate)} kbit/s` : null].filter(Boolean).join(', ')],
              ['Where', file.path],
            ]}
          />
          <p className="mt-2 text-xs text-muted">
            {fromMb ? 'The credits from the file’s tags and MusicBrainz.' : 'The credits from the file’s tags.'}
          </p>
        </Section>
      )}
    </>
  )
}

function AlbumAbout({
  album,
  liner,
  mb,
  onTrack,
  onArtist,
}: {
  album: Album
  liner?: LinerNotes
  mb: Mb
  onTrack: (key: number) => void
  onArtist?: () => void
}) {
  const release = liner?.release
  const sound = liner?.sound
  const length = album.tracks.reduce((n, t) => n + (t.duration_ms ?? 0), 0)
  const files = (liner?.tracks ?? []).flatMap((t) => (t.file ? [t.file] : []))
  const formats = [...new Set(files.map((f) => fileFormat(f, false)))]
  const size = files.reduce((n, f) => n + f.size, 0)
  const produced = merged(mb.data?.credits ?? []).filter((c) => c.role === 'Produced by' || c.role === 'Mixed by')
  const writers = (key: number) => {
    const mine = liner?.tracks.find((t) => t.item_key === key)?.writers ?? []
    if (mine.length) return mine
    return mb.data?.tracks.find((t) => t.item_key === key)?.credits.find((c) => c.role === 'Written by')?.names ?? []
  }
  const keys = sound?.keys ?? []
  return (
    <>
      <div className="grid gap-x-7 md:grid-cols-[1.35fr_1fr]">
        <Section title="Release details">
          <Rows
            rows={[
              [
                'Artist',
                album.artist_title && onArtist ? (
                  <button type="button" onClick={onArtist} className={link}>
                    {album.artist_title}
                  </button>
                ) : (
                  album.artist_title
                ),
              ],
              ['Released', released(album, liner)],
              ['Label', [release?.label, release?.catalog_number].filter(Boolean).join(' · ')],
              [
                'Type',
                [album.release_type, `${album.tracks.length} ${album.tracks.length === 1 ? 'track' : 'tracks'}`, formatDuration(length)]
                  .filter(Boolean)
                  .join(', '),
              ],
              ...produced.map((c): [string, ReactNode] => [c.role, c.names.join(', ')]),
              ['Barcode', release?.barcode],
            ]}
          />
          <MbStatus mb={mb} />
        </Section>
        {sound && (keys.length > 0 || sound.tempo_low !== null || sound.styles.length > 0) && (
          <Section title="Sound analysis">
            <dl className="grid gap-2">
              {keys.length > 0 && (
                <div>
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-muted">{keys.length > 1 ? 'Keys' : 'Key'}</dt>
                  <dd className="font-medium">{keys.length > 1 ? `Mostly ${keys.join(', ')}` : keys[0]}</dd>
                </div>
              )}
              {sound.tempo_low !== null && (
                <div>
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-muted">Tempo</dt>
                  <dd className="font-medium">
                    {sound.tempo_low === sound.tempo_high ? sound.tempo_low : `${sound.tempo_low}–${sound.tempo_high}`} BPM
                  </dd>
                </div>
              )}
              {sound.styles.length > 0 && (
                <div>
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-muted">Sounds like</dt>
                  <dd className="font-medium">{sound.styles.join(', ')}</dd>
                </div>
              )}
            </dl>
            <p className="mt-2 text-xs text-muted">
              Across its {formatCountInText(sound.tracks)} analysed {sound.tracks === 1 ? 'track' : 'tracks'}, from Humpback’s own analysis.
            </p>
          </Section>
        )}
      </div>
      <Section title="Track list">
        <ol className="grid">
          {album.tracks.map((t) => {
            const who = writers(t.item_key)
            return (
              <li key={t.item_key}>
                <button
                  type="button"
                  onClick={() => onTrack(t.item_key)}
                  className="flex w-full items-baseline gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-surface-2"
                >
                  <span className="w-7 shrink-0 text-right tabular-nums text-muted">{t.number ?? ''}</span>
                  <span className="min-w-0 flex-1 truncate">{t.title}</span>
                  {who.length > 0 && <CutText text={who.join(', ')} className="max-w-[16rem] text-muted" />}
                  {/* (Always shown: what's cut is the writers.) */}
                  <span className="shrink-0 tabular-nums text-muted">
                    {who.length > 0 && t.duration_ms ? '· ' : ''}
                    {formatDuration(t.duration_ms)}
                  </span>
                </button>
              </li>
            )
          })}
        </ol>
        {formats.length > 0 && (
          <p className="mt-2 text-xs text-muted">{[formats.join('; '), size ? formatBytes(size) : null].filter(Boolean).join(' · ')}</p>
        )}
      </Section>
    </>
  )
}
