import { useMemo, useRef, useState } from 'react'
import { errorMessage, type Schemas } from '../api/client'
import {
  useArtistPhotos,
  useArtPresets,
  useArtPreview,
  useUnsplashChosen,
  useUnsplashSearch,
  useUploadPlaylistImage,
  type ArtPreset,
  type ArtStyle,
  type PlaylistArt,
  type UnsplashPhoto,
} from '../api/playlistArt'
import { coloursUsed, fitText, useSettled } from '../artStyles'
import { ColourPickers } from './ArtStyleEditor'
import { Segmented } from './Segmented'
import { Button, Notice, Spinner } from './ui'

type Kind = PlaylistArt['kind']
const KINDS: [Kind, string][] = [
  ['preset', 'Preset'],
  ['upload', 'Upload'],
  ['photo', 'Unsplash'],
  ['none', 'None'],
]

/** Unsplash: search, choose a photo (Unsplash is told), each credited to its photographer. */
function UnsplashPhotos({
  serverId,
  chosen,
  onChoose,
}: {
  serverId: number
  chosen: string | null
  onChoose: (photo: UnsplashPhoto) => void
}) {
  const [typed, setTyped] = useState('')
  const [page, setPage] = useState(1)
  const q = useSettled(typed.trim(), 500)
  const found = useUnsplashSearch(serverId, q, page)
  const told = useUnsplashChosen(serverId)
  return (
    <div className="space-y-2">
      <input
        type="search"
        value={typed}
        onChange={(e) => {
          setTyped(e.target.value)
          setPage(1)
        }}
        placeholder="Search Unsplash, e.g. night road"
        aria-label="Search Unsplash"
        className="w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-sm"
      />
      {found.isError && <Notice tone="error">{errorMessage(found.error)}</Notice>}
      {found.data && !found.data.configured && (
        <Notice>Unsplash isn’t set up here: an admin can add its key in Settings → Services → Playlists.</Notice>
      )}
      {found.data?.configured && found.data.results.length === 0 && <p className="text-xs text-muted">No photos for that.</p>}
      {found.data && found.data.results.length > 0 && (
        <>
          <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4" aria-label="Photos on Unsplash">
            {found.data.results.map((photo) => (
              <li key={photo.id} className="min-w-0 space-y-0.5">
                <button
                  type="button"
                  aria-pressed={chosen === photo.id}
                  aria-label={photo.description || `Photo by ${photo.photographer}`}
                  onClick={() => {
                    onChoose(photo)
                    told.mutate(photo.download_location)
                  }}
                  className={`block aspect-square w-full overflow-hidden rounded-md border-2 ${chosen === photo.id ? 'border-accent' : 'border-transparent'}`}
                >
                  <img src={photo.thumb} alt="" loading="lazy" className="size-full object-cover" />
                </button>
                <a
                  href={photo.photographer_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block truncate text-[11px] text-muted hover:underline"
                >
                  {photo.photographer}
                </a>
              </li>
            ))}
          </ul>
          <div className="flex items-center gap-2 text-xs text-muted">
            <span>
              Photos from{' '}
              <a
                href="https://unsplash.com/?utm_source=plekstender&utm_medium=referral"
                target="_blank"
                rel="noopener noreferrer"
                className="underline"
              >
                Unsplash
              </a>
              . The name always goes on the photo, in the preset’s style.
            </span>
            {found.data.pages > 1 && (
              <span className="ml-auto flex gap-1">
                <Button size="xs" variant="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
                  ‹ Back
                </Button>
                <Button size="xs" variant="ghost" disabled={page >= found.data.pages} onClick={() => setPage((p) => p + 1)}>
                  More ›
                </Button>
              </span>
            )}
          </div>
        </>
      )}
    </div>
  )
}

/** A server-drawn image for a playlist, settling a moment after the last change. */
function useImage(serverId: number, body: Schemas['ArtPreviewIn'] | null) {
  const settled = useSettled(JSON.stringify(body))
  const parsed = useMemo(() => JSON.parse(settled) as Schemas['ArtPreviewIn'] | null, [settled])
  return useArtPreview(serverId, parsed)
}

function PresetTile({
  serverId,
  preset,
  title,
  on,
  onPick,
}: {
  serverId: number
  preset: ArtPreset
  title: string
  on: boolean
  onPick: () => void
}) {
  const image = useImage(serverId, { style: preset.style, title: title || 'Your playlist', seed: 0, size: 160, name_on_image: true })
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onPick}
      className={`flex min-w-0 flex-col gap-1 rounded-lg border p-1 text-left ${on ? 'border-accent bg-surface-2' : 'border-transparent hover:bg-surface-2'}`}
    >
      <span className="block aspect-square w-full overflow-hidden rounded-md bg-surface-2">
        {image.data && <img src={image.data.image} alt="" className="size-full" />}
      </span>
      <span className="truncate text-xs">{preset.name}</span>
    </button>
  )
}

/** "3. Save to Plex" → Image: one of the server's presets (its colours changed for this
 * playlist if wanted, and for an artist photo, a photo chosen or random), an upload, or none. */
export function PlaylistImagePicker({
  serverId,
  title,
  art,
  onChange,
  artistKey,
}: {
  serverId: number
  title: string
  art: PlaylistArt
  onChange: (art: PlaylistArt) => void
  /** The playlist's main artist (for an artist photo), if known. */
  artistKey: number | null
}) {
  const presets = useArtPresets(serverId)
  const upload = useUploadPlaylistImage(serverId)
  const file = useRef<HTMLInputElement>(null)
  const set = (patch: Partial<PlaylistArt>) => onChange({ ...art, ...patch })
  const list = presets.data ?? []
  const preset = list.find((p) => p.id === art.preset_id) ?? list.find((p) => (art.gigs ? p.for_gigs : p.is_default)) ?? list[0]
  const style: ArtStyle | null = preset ? { ...preset.style, ...(art.colors ? { colors: art.colors } : {}) } : null
  const isPhoto = art.kind === 'preset' && style?.background === 'artist'
  const photos = useArtistPhotos(serverId, isPhoto ? artistKey : null)
  const image = useImage(
    serverId,
    style && art.kind !== 'none' && (art.kind !== 'upload' || art.upload) && (art.kind !== 'photo' || art.unsplash)
      ? {
          style,
          title: title || 'Your playlist',
          seed: art.seed ?? 0,
          size: 400,
          artist_key: artistKey,
          photo: isPhoto ? (art.photo ?? null) : null,
          upload: art.kind === 'upload' ? art.upload : null,
          unsplash_url: art.kind === 'photo' ? (art.unsplash?.url ?? null) : null,
          name_on_image: art.kind !== 'upload' || art.name_on_upload !== false,
        }
      : null,
  )

  if (presets.isPending) return <Spinner />
  if (presets.isError) return <Notice tone="error">{errorMessage(presets.error)}</Notice>
  const kind = art.kind ?? 'none'
  return (
    <div className="space-y-3">
      <Segmented label="Image" value={kind} options={KINDS} onChange={(k) => set({ kind: k })} />
      {kind === 'preset' && (
        <>
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
            {list.map((p) => (
              <PresetTile
                key={p.id}
                serverId={serverId}
                preset={p}
                title={title}
                on={p.id === preset?.id}
                onPick={() => set({ preset_id: p.id, colors: null, photo: null })}
              />
            ))}
          </div>
          {style && coloursUsed(style) > 0 && (
            <div className="space-y-1.5">
              <span className="flex items-center gap-2 text-sm font-medium">
                Colours
                {art.colors && (
                  <button type="button" onClick={() => set({ colors: null })} className="text-xs font-normal text-accent hover:underline">
                    the preset’s
                  </button>
                )}
              </span>
              <ColourPickers style={style} onChange={(colors) => set({ colors })} />
            </div>
          )}
          {isPhoto && (
            <div className="space-y-1.5">
              <span className="block text-sm font-medium">Photo</span>
              {artistKey === null ? (
                <p className="text-xs text-muted">
                  Add an artist to choose one of their photos; otherwise one of the playlist’s artist, at random.
                </p>
              ) : photos.data && photos.data.length > 0 ? (
                <div className="flex gap-2 overflow-x-auto pb-1" role="group" aria-label="Photo">
                  <button
                    type="button"
                    aria-pressed={!art.photo}
                    onClick={() => set({ photo: null })}
                    className={`flex size-16 shrink-0 items-center justify-center rounded-md border text-xs ${!art.photo ? 'border-accent bg-surface-2' : 'border-border hover:bg-surface-2'}`}
                  >
                    Random
                  </button>
                  {photos.data.map((p, i) => (
                    <button
                      key={p.url}
                      type="button"
                      aria-pressed={art.photo === p.url}
                      aria-label={`Photo ${i + 1}`}
                      onClick={() => set({ photo: p.url })}
                      className={`size-16 shrink-0 overflow-hidden rounded-md border-2 ${art.photo === p.url ? 'border-accent' : 'border-transparent'}`}
                    >
                      <img src={p.thumb} alt="" loading="lazy" className="size-full object-cover" />
                    </button>
                  ))}
                </div>
              ) : (
                photos.data && (
                  <p className="text-xs text-muted">fanart.tv has no photos of them (or there’s no fanart.tv key): a gradient instead.</p>
                )
              )}
            </div>
          )}
        </>
      )}
      {kind === 'upload' && (
        <div className="space-y-2">
          <input
            ref={file}
            type="file"
            accept="image/*"
            className="sr-only"
            aria-label="Choose an image"
            onChange={(e) => {
              const chosen = e.target.files?.[0]
              if (chosen) upload.mutate(chosen, { onSuccess: (r) => set({ upload: r.upload_id }) })
            }}
          />
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" busy={upload.isPending} onClick={() => file.current?.click()}>
              {art.upload ? 'Choose another image' : 'Choose an image'}
            </Button>
            <span className="text-xs text-muted">JPEG, PNG or WebP, up to 15 MB. It’s cropped to a square.</span>
          </div>
          {upload.isError && <Notice tone="error">{errorMessage(upload.error)}</Notice>}
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={art.name_on_upload !== false} onChange={(e) => set({ name_on_upload: e.target.checked })} />
            Put the name on it, in the style of {preset?.name ?? 'the default preset'}
          </label>
        </div>
      )}
      {kind === 'photo' && (
        <UnsplashPhotos
          serverId={serverId}
          chosen={art.unsplash?.id ?? null}
          onChoose={(photo) =>
            set({
              unsplash: {
                id: photo.id,
                url: photo.url,
                photographer: photo.photographer,
                photographer_url: photo.photographer_url,
                page_url: photo.page_url,
              },
            })
          }
        />
      )}
      {kind === 'none' && <p className="text-sm text-muted">No image from Plekstender: Plex shows its own mosaic of the album covers.</p>}
      {image.data && kind !== 'none' && (
        <div className="space-y-2">
          <div className="relative w-56 overflow-hidden rounded-lg">
            <img src={image.data.image} alt={`The image for “${title}”`} className="aspect-square w-full" />
            {image.isFetching && (
              <span className="absolute right-1.5 top-1.5">
                <Spinner small />
              </span>
            )}
          </div>
          {kind === 'preset' && !art.photo && (
            <Button size="sm" onClick={() => set({ seed: (art.seed ?? 0) + 1 })}>
              ↻ New background
            </Button>
          )}
          {kind === 'photo' && art.unsplash && <UnsplashCredit photo={art.unsplash} />}
          {image.data.fits ? (
            <p className="text-xs text-muted">{fitText(image.data)}</p>
          ) : (
            <Notice tone="warn">
              This name is too long to read on the image. Shorten it, or save anyway and the image says “{image.data.shown}”.
            </Notice>
          )}
        </div>
      )}
    </div>
  )
}

/** "Photo by X on Unsplash", with links, as Unsplash asks wherever its photo is shown. */
export function UnsplashCredit({ photo }: { photo: NonNullable<PlaylistArt['unsplash']> }) {
  return (
    <p className="text-xs text-muted">
      Photo by{' '}
      <a href={photo.photographer_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
        {photo.photographer}
      </a>{' '}
      on{' '}
      <a href={photo.page_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
        Unsplash
      </a>
    </p>
  )
}
