import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useSoundQuality } from '../api/files'
import { formatCount } from '../format'
import { Dialog } from './Dialog'
import { Segmented } from './Segmented'
import { Notice, Spinner } from './ui'

type Album = Schemas['AlbumSoundOut']
type List = 'lossy' | 'clipped'

function kHz(hz: number): string {
  return `${(hz / 1000).toFixed(1)} kHz`
}

/** Library → Edit → Tags → Sound quality (beta): albums that don't sound as good as their
 * format says, by Plekstender's own analysis. A list to look at: nothing is changed. */
export function SoundQualityDialog({ serverId, onClose }: { serverId: number; onClose: () => void }) {
  const found = useSoundQuality(serverId)
  const [list, setList] = useState<List>('lossy')
  const d = found.data
  const albums = d ? d[list] : []
  return (
    <Dialog
      title="Sound quality (beta)"
      subtitle="Albums that don't sound as good as their format says, going by what Plekstender's own analysis has measured of each track. Nothing is changed: it's a list of albums worth finding a better copy of."
      onClose={onClose}
    >
      <div className="space-y-4 text-sm">
        {found.isPending ? (
          <Spinner />
        ) : found.isError ? (
          <Notice tone="error">{errorMessage(found.error)}</Notice>
        ) : d!.tracks === 0 ? (
          <p className="text-muted">Nothing has been measured yet: the list fills in as Plekstender analyses the library.</p>
        ) : (
          <>
            <Segmented
              label="Which albums"
              value={list}
              options={[
                ['lossy', `From lossy files (${formatCount(d!.lossy.length)})`],
                ['clipped', `Clipped (${formatCount(d!.clipped.length)})`],
              ]}
              onChange={setList}
            />
            <p className="text-muted">
              {list === 'lossy'
                ? 'Lossless albums where no track reaches as high as a real lossless file does, and every track stops at the same height: the mark of files made from MP3s or the like. The lower they stop, the surer it is; just above 20 kHz it may only be how the album was made.'
                : 'Albums mastered so loud that the peaks are cut off. Nothing is wrong with the files: another edition of the album may sound better.'}{' '}
              Out of {formatCount(d!.tracks)} tracks measured so far.
            </p>
            {albums.length === 0 ? (
              <p>None found.</p>
            ) : (
              <ul className="divide-y divide-border">
                {albums.map((a) => (
                  <Row key={a.rating_key} album={a} list={list} onOpen={onClose} />
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </Dialog>
  )
}

function Row({ album, list, onOpen }: { album: Album; list: List; onOpen: () => void }) {
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 py-2">
      <Link to={`/library/albums/${album.rating_key}`} onClick={onOpen} className="min-w-0 hover:underline">
        <span className="font-medium">
          {album.artist ? `${album.artist} · ` : ''}
          {album.title}
        </span>
        {album.year ? <span className="text-muted"> ({album.year})</span> : null}
      </Link>
      <span className="shrink-0 text-muted tabular-nums">
        {list === 'lossy' ? `Nothing above ${kHz(album.cutoff_hz)}` : `${(album.clipped_share * 100).toFixed(1)}% clipped`} ·{' '}
        {formatCount(album.tracks)} tracks
      </span>
    </li>
  )
}
