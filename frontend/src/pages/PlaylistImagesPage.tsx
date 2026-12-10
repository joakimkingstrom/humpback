import { useMemo, useState } from 'react'
import { errorMessage, type Schemas } from '../api/client'
import { useArtPresets, useArtPreview, useEditArtPresets, type ArtPreset, type ArtStyle } from '../api/playlistArt'
import { fitText, useSettled } from '../artStyles'
import { ArtStyleEditor } from '../components/ArtStyleEditor'
import { Button, Card, Columns, Notice, Spinner } from '../components/ui'
import { fieldClass } from '../components/looks'
import { useLibraryServer } from '../components/useLibraryServer'

const OTHER_NAMES = [
  'Chill',
  'What 1000mods has been playing lately',
  'Tracks about the sea, the sky, and everything in between that we ever loved',
]

/** A preview drawn by the server, `size` px, with what it says about the name under it. */
function Preview({
  serverId,
  style,
  title,
  seed,
  size,
  className,
  note = false,
}: {
  serverId: number
  style: ArtStyle
  title: string
  seed: number
  size: number
  className: string
  note?: boolean
}) {
  // Compared as text: a new object each render would never settle.
  const settled = useSettled(JSON.stringify({ style, title, seed, size }))
  const body = useMemo(() => JSON.parse(settled) as Schemas['ArtPreviewIn'], [settled])
  const preview = useArtPreview(serverId, body)
  return (
    <div className="space-y-1.5">
      <div className={`pop-outline relative overflow-hidden rounded-lg border border-border bg-surface-2 ${className}`}>
        {preview.data && <img src={preview.data.image} alt={`“${title}” as a playlist image`} className="size-full" />}
        {preview.isFetching && (
          <span className="absolute right-1.5 top-1.5">
            <Spinner small />
          </span>
        )}
      </div>
      {preview.isError && <p className="text-xs text-danger">{errorMessage(preview.error)}</p>}
      {note && preview.data && (
        <p className={`text-xs leading-snug ${preview.data.fits ? 'text-muted' : 'text-warn'}`}>{fitText(preview.data)}</p>
      )}
    </div>
  )
}

/** Settings → Library → Playlist images (server owners): the looks people choose from for
 * their playlists' images, with live previews. */
export function PlaylistImagesPage() {
  const { active, blocker } = useLibraryServer()
  if (blocker) return blocker
  if (!active!.is_owner) return <Notice>Only the owner of {active!.name} can change its playlist images.</Notice>
  return <Presets serverId={active!.id} />
}

function Presets({ serverId }: { serverId: number }) {
  const presets = useArtPresets(serverId)
  const edit = useEditArtPresets(serverId)
  const [chosenId, setChosenId] = useState<number | null>(null)
  const [draft, setDraft] = useState<{ id: number; name: string; style: ArtStyle } | null>(null)
  const [sample, setSample] = useState('Tracks for a long drive')
  const [seed, setSeed] = useState(0)
  if (presets.isPending) return <Spinner />
  if (presets.isError) return <Notice tone="error">{errorMessage(presets.error)}</Notice>
  const list = presets.data
  const chosen = list.find((p) => p.id === chosenId) ?? list[0]
  const current = draft && draft.id === chosen.id ? draft : { id: chosen.id, name: chosen.name, style: chosen.style }
  const changed =
    draft !== null &&
    draft.id === chosen.id &&
    JSON.stringify(draft) !== JSON.stringify({ id: chosen.id, name: chosen.name, style: chosen.style })
  const pick = (p: ArtPreset) => {
    setChosenId(p.id)
    setDraft(null)
  }
  const error = [edit.add, edit.save, edit.remove, edit.role].find((m) => m.isError)?.error

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        The looks people choose from for their playlists’ images. The default is used for playlists made in one click (the word cloud,
        covers), and one is used for pre- and post-gig playlists.
      </p>
      {error && <Notice tone="error">{errorMessage(error)}</Notice>}
      {/* The presets (a new one first) beside the chosen one's settings; its preview below. */}
      <Columns
        left={
          <Card title="Presets">
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-2">
              <li className="min-w-0">
                <Button
                  variant="ghost"
                  size="sm"
                  className="aspect-square h-full w-full border border-dashed border-border"
                  busy={edit.add.isPending}
                  onClick={() =>
                    edit.add.mutate(
                      { name: `${current.name} (copy)`, style: current.style },
                      {
                        onSuccess: (made) => {
                          setChosenId(made.id)
                          setDraft(null)
                        },
                      },
                    )
                  }
                >
                  + New preset
                </Button>
              </li>
              {list.map((p) => (
                <li key={p.id} className="min-w-0">
                  <button
                    type="button"
                    aria-pressed={p.id === chosen.id}
                    onClick={() => pick(p)}
                    className={`flex w-full flex-col gap-1.5 rounded-lg border p-1.5 text-left ${
                      p.id === chosen.id ? 'border-accent bg-surface-2' : 'border-transparent hover:bg-surface-2'
                    }`}
                  >
                    <Preview serverId={serverId} style={p.style} title="Daily mix" seed={0} size={320} className="aspect-square w-full" />
                    <span className="min-w-0 space-y-0.5 px-0.5">
                      <span className="block truncate text-sm font-medium" title={p.name}>
                        {p.name}
                      </span>
                      <span className="flex flex-wrap gap-1">
                        {p.is_default && (
                          <span className="rounded-full bg-accent/15 px-2 text-[11px] font-semibold text-accent">Default</span>
                        )}
                        {p.for_gigs && <span className="rounded-full bg-accent/15 px-2 text-[11px] font-semibold text-accent">Gigs</span>}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        }
        right={
          <Card title="Preset editor">
            <div className="space-y-5">
              <label className="block space-y-1.5">
                <span className="block text-sm font-medium">Name</span>
                <input
                  type="text"
                  value={current.name}
                  maxLength={80}
                  onChange={(e) => setDraft({ ...current, name: e.target.value })}
                  className={`w-full ${fieldClass}`}
                />
              </label>
              <ArtStyleEditor style={current.style} onChange={(style) => setDraft({ ...current, style })} />
              <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
                <Button
                  variant="primary"
                  disabled={!changed || !current.name.trim()}
                  busy={edit.save.isPending}
                  onClick={() => edit.save.mutate(current, { onSuccess: () => setDraft(null) })}
                >
                  Save
                </Button>
                {changed && (
                  <Button variant="ghost" onClick={() => setDraft(null)}>
                    Undo changes
                  </Button>
                )}
                <span className="ml-auto flex flex-wrap gap-2">
                  <Button size="sm" disabled={chosen.is_default} onClick={() => edit.role.mutate({ id: chosen.id, role: 'default' })}>
                    {chosen.is_default ? 'The default' : 'Make the default'}
                  </Button>
                  <Button size="sm" disabled={chosen.for_gigs} onClick={() => edit.role.mutate({ id: chosen.id, role: 'gigs' })}>
                    {chosen.for_gigs ? 'Used for gigs' : 'Use for gig playlists'}
                  </Button>
                  <Button
                    variant="danger"
                    size="sm"
                    disabled={chosen.is_default || chosen.for_gigs}
                    title={chosen.is_default || chosen.for_gigs ? 'Make another preset the default first' : undefined}
                    busy={edit.remove.isPending}
                    onClick={() => edit.remove.mutate(chosen.id, { onSuccess: () => setChosenId(null) })}
                  >
                    Delete
                  </Button>
                </span>
              </div>
            </div>
          </Card>
        }
      />

      <Card title="Preview">
        <div className="space-y-4">
          <label className="block space-y-1.5">
            <span className="block text-sm font-medium">Try a name</span>
            <input
              type="text"
              value={sample}
              maxLength={200}
              onChange={(e) => setSample(e.target.value)}
              className={`w-full ${fieldClass}`}
            />
          </label>
          <Preview
            serverId={serverId}
            style={current.style}
            title={sample}
            seed={seed}
            size={600}
            className="aspect-square w-full max-w-md"
            note
          />
          <Button size="sm" onClick={() => setSeed((s) => s + 1)}>
            ↻ New background
          </Button>
          <div className="flex items-end gap-3 border-t border-border pt-3">
            <p className="flex-1 text-xs text-muted">As small as a list shows it: still readable?</p>
            {/* (The big one, shown small: the same picture, no more asked of the server.) */}
            <Preview serverId={serverId} style={current.style} title={sample} seed={seed} size={600} className="size-[72px]" />
            <Preview serverId={serverId} style={current.style} title={sample} seed={seed} size={600} className="size-11" />
          </div>
          <div className="space-y-2 border-t border-border pt-3">
            <p className="text-sm font-medium">Other names</p>
            <div className="grid max-w-2xl grid-cols-3 gap-2">
              {OTHER_NAMES.map((name) => (
                <Preview
                  key={name}
                  serverId={serverId}
                  style={current.style}
                  title={name}
                  seed={seed}
                  size={240}
                  className="aspect-square w-full"
                  note
                />
              ))}
            </div>
          </div>
        </div>
      </Card>
    </div>
  )
}
