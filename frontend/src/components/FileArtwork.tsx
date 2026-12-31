import { Select } from './Select'
import { useState } from 'react'
import { errorMessage } from '../api/client'
import {
  pictureUrl,
  useAlbumArtwork,
  useArtworkSummary,
  useEmbedCover,
  useSaveFolderCover,
  useShrinkCovers,
  type AlbumArtwork,
} from '../api/files'
import { formatCount } from '../format'
import { Button, Card, Notice } from './ui'

const SIZES: [number, string][] = [
  [600, '600 px (older car stereos)'],
  [1000, '1000 px (most players)'],
  [1500, '1500 px'],
]

function kb(bytes: number) {
  return bytes >= 1_000_000 ? `${(bytes / 1_000_000).toFixed(1)} MB` : `${Math.round(bytes / 1000)} KB`
}

function Picture({
  libraryId,
  sha1,
  caption,
  warn,
}: {
  libraryId: number
  sha1: string | null | undefined
  caption: string
  warn?: string
}) {
  return (
    <figure className="w-32 space-y-1">
      {sha1 ? (
        <img src={pictureUrl(libraryId, sha1)} alt="" className="size-32 rounded-lg bg-surface-2 object-cover" />
      ) : (
        <span aria-hidden className="block size-32 rounded-lg bg-surface-2" />
      )}
      <figcaption className="text-xs text-muted">
        {caption}
        {warn && <span className="block text-warn">{warn}</span>}
      </figcaption>
    </figure>
  )
}

/**
 * An album's artwork in the files: the folder's cover.jpg (and the like) and the covers in
 * its songs, side by side; put one cover in every song, or save a cover.jpg.
 */
export function AlbumArtworkCard({ libraryId, albumKey, canWrite }: { libraryId: number; albumKey: number; canWrite: boolean }) {
  const art = useAlbumArtwork(libraryId, albumKey)
  if (!art.data || art.data.songs === 0) return null
  return (
    <Card title="Artwork in the files" collapsible="album-artwork">
      <ArtworkBody libraryId={libraryId} albumKey={albumKey} art={art.data} canWrite={canWrite} />
    </Card>
  )
}

function ArtworkBody({
  libraryId,
  albumKey,
  art,
  canWrite,
}: {
  libraryId: number
  albumKey: number
  art: AlbumArtwork
  canWrite: boolean
}) {
  const covers = art.folder_images.filter((i) => i.kind === 'cover' && i.sha1 && !i.error)
  const sources: [string, string][] = [
    ...covers.map((i): [string, string] => [`folder:${i.path}`, i.path.split('/').at(-1) ?? i.path]),
    ...(art.plex_poster ? [['plex', 'The library’s cover'] as [string, string]] : []),
  ]
  const [source, setSource] = useState(sources[0]?.[0] ?? '')
  const [maxPx, setMaxPx] = useState(1000)
  const embed = useEmbedCover(libraryId, albumKey)
  const save = useSaveFolderCover(libraryId, albumKey)
  const mostUsed = art.covers[0]
  const hasFolderCover = covers.length > 0
  const allSame = art.covers.length === 1 && art.without_cover === 0

  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap gap-6">
        <section className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">In the folder</h3>
          <div className="flex flex-wrap gap-3">
            {art.folder_images.length ? (
              art.folder_images.map((i) => (
                <Picture
                  key={i.path}
                  libraryId={libraryId}
                  sha1={i.sha1}
                  caption={`${i.path.split('/').at(-1)}${i.width ? ` · ${i.width}×${i.height}` : ''} · ${kb(i.size)}`}
                  warn={i.error ?? undefined}
                />
              ))
            ) : (
              <p className="text-muted">No cover.jpg or folder.jpg.</p>
            )}
          </div>
        </section>
        <section className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">In the tracks</h3>
          <div className="flex flex-wrap gap-3">
            {art.covers.map((c) => (
              <Picture
                key={c.sha1}
                libraryId={libraryId}
                sha1={c.sha1}
                caption={`${c.files} of ${art.songs} ${art.songs === 1 ? 'track' : 'tracks'}${c.width ? ` · ${c.width}×${c.height}` : ''} · ${kb(c.bytes)}`}
                warn={c.oversized ? 'Larger than the size album covers are kept at' : undefined}
              />
            ))}
            {art.without_cover > 0 && (
              <p className="self-center text-muted">
                {art.without_cover === art.songs ? 'No track has a cover.' : `${art.without_cover} without a cover.`}
              </p>
            )}
          </div>
        </section>
      </div>

      {canWrite ? (
        <div className="space-y-3 border-t border-border pt-3">
          {sources.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <span>{allSame ? 'Replace the cover in every track with' : 'Embed the same cover in every track:'}</span>
              <Select
                size="sm"
                label="Cover to use"
                value={source}
                options={sources.map(([value, label]) => ({ value, label }))}
                onChange={setSource}
              />
              <Select
                size="sm"
                label="Largest size"
                value={maxPx}
                options={SIZES.map(([px, label]) => ({ value: px, label }))}
                onChange={setMaxPx}
              />
              <Button
                variant="secondary"
                size="sm"
                busy={embed.isPending}
                onClick={() =>
                  embed.mutate(
                    source === 'plex'
                      ? { source: 'plex', max_px: maxPx }
                      : { source: 'folder', path: source.slice('folder:'.length), max_px: maxPx },
                  )
                }
              >
                Embed in {art.songs} {art.songs === 1 ? 'track' : 'tracks'}
              </Button>
            </div>
          )}
          {!hasFolderCover && (mostUsed || art.plex_poster) && (
            <div className="flex flex-wrap items-center gap-2">
              <span>No cover.jpg yet. Save</span>
              {mostUsed && (
                <Button
                  variant="secondary"
                  size="sm"
                  busy={save.isPending && save.variables?.source === 'embedded'}
                  onClick={() => save.mutate({ source: 'embedded', sha1: mostUsed.sha1, name: 'cover.jpg' })}
                >
                  the tracks' cover
                </Button>
              )}
              {art.plex_poster && (
                <Button
                  variant="secondary"
                  size="sm"
                  busy={save.isPending && save.variables?.source === 'plex'}
                  onClick={() => save.mutate({ source: 'plex', name: 'cover.jpg' })}
                >
                  The library’s cover
                </Button>
              )}
            </div>
          )}
          <p className="text-xs text-muted">
            Covers embedded in tracks are saved as JPEGs that players can show (not progressive, no larger than the size chosen). The
            pictures they replace are kept, so you can undo it.
          </p>
          {(embed.isSuccess || save.isSuccess) && <Notice>Writing in the background. See the tag history below.</Notice>}
          {embed.isError && <Notice tone="error">{errorMessage(embed.error)}</Notice>}
          {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        </div>
      ) : (
        <p className="text-xs text-muted">Turn on Allow changing files (Settings → Library → Folders) to embed or save covers.</p>
      )}
    </div>
  )
}

/** Library-wide: songs without covers, covers too big for players (and shrinking them). */
export function ArtworkSummaryCard({ libraryId, canWrite }: { libraryId: number; canWrite: boolean }) {
  const summary = useArtworkSummary(libraryId)
  const shrink = useShrinkCovers(libraryId)
  const [maxPx, setMaxPx] = useState(1000)
  const s = summary.data
  if (!s || s.songs === 0) return null
  return (
    <Card title="Album artwork">
      <div className="space-y-3 text-sm">
        <ul className="space-y-1">
          <li>
            {formatCount(s.songs - s.without_cover)} of {formatCount(s.songs)} tracks have a cover in the file.
          </li>
          <li>{formatCount(s.folders_without_cover)} folders with tracks have no cover.jpg or folder.jpg.</li>
          {s.oversized_px != null && (
            <li className={s.oversized ? 'text-warn' : undefined}>
              {formatCount(s.oversized)} embedded {s.oversized === 1 ? 'cover is' : 'covers are'} larger than the size album covers are kept
              at (over {formatCount(s.oversized_px)} px).
            </li>
          )}
        </ul>
        {s.oversized > 0 &&
          (canWrite ? (
            <div className="flex flex-wrap items-center gap-2">
              <Select
                size="sm"
                label="Shrink to"
                value={maxPx}
                options={SIZES.map(([px, label]) => ({ value: px, label }))}
                onChange={setMaxPx}
              />
              <Button variant="secondary" busy={shrink.isPending} onClick={() => shrink.mutate(maxPx)}>
                Shrink {formatCount(s.oversized)} {s.oversized === 1 ? 'cover' : 'covers'}
              </Button>
            </div>
          ) : (
            <p className="text-xs text-muted">Turn on Allow changing files (above) to shrink them.</p>
          ))}
        {shrink.isSuccess && <Notice>Shrinking in the background. Follow it in Edit → Tags → History.</Notice>}
        {shrink.isError && <Notice tone="error">{errorMessage(shrink.error)}</Notice>}
        <p className="text-xs text-muted">Album pages show each album’s covers, and can embed or save them.</p>
      </div>
    </Card>
  )
}
