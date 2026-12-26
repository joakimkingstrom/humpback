import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useMerge, useMergeCandidates, useMerges, useTakeBackMerge, type MergeKind, type MergeSide } from '../api/merges'
import { formatCount, formatRelative } from '../format'
import { showNote } from '../player/engine'
import { Dialog } from './Dialog'
import { Artwork } from './library'
import { fieldClass, iconButton } from './looks'
import { Tooltip } from './Tooltip'
import { Badge, Button, Card, Notice, Spinner, UndoIcon } from './ui'

const many = (n: number, what: string) => `${formatCount(n)} ${what}${n === 1 ? '' : 's'}`

/** What tells two of the same name apart: an album's artist, year, tracks and folder, an
 * artist's albums. */
function about(kind: MergeKind, side: MergeSide): string {
  const parts =
    kind === 'album'
      ? [side.artist, side.year, side.tracks != null ? many(side.tracks, 'track') : null]
      : [side.albums != null ? many(side.albums, 'album') : null]
  return parts.filter(Boolean).join(' · ')
}

function Side({ libraryId, kind, side }: { libraryId: number; kind: MergeKind; side: MergeSide }) {
  return (
    <>
      <Artwork
        libraryId={libraryId}
        path={side.thumb}
        title={side.title}
        size={96}
        round={kind === 'artist'}
        className={`size-11 shrink-0 ${kind === 'artist' ? 'rounded-full' : 'rounded'}`}
      />
      <span className="min-w-0 flex-1">
        <span className="flex min-w-0 items-center gap-2">
          <span className="truncate font-medium">{side.title}</span>
          {side.mbid && <Badge>MusicBrainz ID</Badge>}
        </span>
        <span className="block truncate text-xs text-muted">{about(kind, side)}</span>
        {side.folder && <span className="block truncate text-xs text-muted">{side.folder}</span>}
      </span>
    </>
  )
}

/**
 * Two artists, or two albums, that are one (admins, a library of Humpback's own): choose
 * the one it's the same as, then which of the two to use from now on. The other one's
 * tracks become part of it. The files aren't changed.
 */
export function MergeDialog({
  libraryId,
  kind,
  itemKey,
  title,
  onClose,
  onMerged,
}: {
  libraryId: number
  kind: MergeKind
  itemKey: number
  title: string
  onClose: () => void
  /** Told which one was kept and which went (a page of the one that went moves on). */
  onMerged?: (kept: number, away: number) => void
}) {
  const [query, setQuery] = useState('')
  const [other, setOther] = useState<MergeSide | null>(null)
  const [keep, setKeep] = useState<number | null>(null)
  const found = useMergeCandidates(kind, itemKey, query.trim())
  const merge = useMerge(libraryId)
  const item = found.data?.item
  const what = kind === 'artist' ? 'artist' : 'album'

  if (other && item) {
    // (Unless chosen: the one with a MusicBrainz ID, else the one with more in it, as the menu
    // is mostly opened on the odd one out.)
    const size = (side: MergeSide) => side.albums ?? side.tracks ?? 0
    const better = Boolean(other.mbid) === Boolean(item.mbid) ? size(other) > size(item) : Boolean(other.mbid)
    const kept = keep ?? (better ? other.item_key : item.item_key)
    const away = kept === item.item_key ? other.item_key : item.item_key
    return (
      <Dialog
        title="Which one should be used?"
        subtitle={`The other ${what}’s ${kind === 'artist' ? 'albums' : 'tracks'} become part of it. It keeps its name, its picture and its details.`}
        onClose={onClose}
      >
        <div className="space-y-3 text-sm">
          <ul className="space-y-2" aria-label="The two versions">
            {[item, other].map((side) => (
              <li key={side.item_key}>
                <button
                  type="button"
                  aria-pressed={kept === side.item_key}
                  onClick={() => setKeep(side.item_key)}
                  className={`flex w-full items-center gap-3 rounded-lg border px-3 py-2 text-left ${
                    kept === side.item_key ? 'border-accent bg-surface-2' : 'border-border hover:bg-surface-2'
                  }`}
                >
                  <Side libraryId={libraryId} kind={kind} side={side} />
                </button>
              </li>
            ))}
          </ul>
          <p className="text-muted">Your music files aren’t changed, and a merge can be taken back in Settings → Library → Merges.</p>
          {merge.isError && <Notice tone="error">{errorMessage(merge.error)}</Notice>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOther(null)}>
              Back
            </Button>
            <Button
              variant="primary"
              disabled={merge.isPending}
              onClick={() =>
                merge.mutate(
                  { kind, away, keep: kept },
                  {
                    onSuccess: (made) => {
                      showNote(`Merged ${made.title} into ${made.into_title}. The library is being updated.`)
                      onMerged?.(kept, away)
                      onClose()
                    },
                  },
                )
              }
            >
              Merge
            </Button>
          </div>
        </div>
      </Dialog>
    )
  }

  const candidates = found.data?.candidates ?? []
  return (
    <Dialog title={`Merge “${title}”`} subtitle={`Choose the ${what} it’s the same as.`} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={kind === 'artist' ? 'Search the artists' : 'Search the albums'}
          aria-label={kind === 'artist' ? 'Search the artists' : 'Search the albums'}
          className={`w-full ${fieldClass}`}
        />
        {found.isPending ? (
          <Spinner small />
        ) : found.isError ? (
          <Notice tone="error">{errorMessage(found.error)}</Notice>
        ) : candidates.length === 0 ? (
          <p className="text-muted">
            {query.trim()
              ? 'Nothing found.'
              : kind === 'artist'
                ? 'No other artist with this name. Use search to find the artist to merge.'
                : 'No other album of this name or by this artist. Use search to find the album to merge.'}
          </p>
        ) : (
          <ul
            className="divide-y divide-border overflow-hidden rounded-lg border border-border"
            aria-label={kind === 'artist' ? 'Artists' : 'Albums'}
          >
            {candidates.map((side) => (
              <li key={side.item_key}>
                <button
                  type="button"
                  onClick={() => {
                    setKeep(null)
                    setOther(side)
                  }}
                  className="flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-surface-2"
                >
                  <Side libraryId={libraryId} kind={kind} side={side} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Dialog>
  )
}

/** What's been merged by hand, each to take back (Settings → Library → Merges). */
export function MergedCard({ libraryId }: { libraryId: number }) {
  const merges = useMerges()
  const back = useTakeBackMerge(libraryId)
  const rows = merges.data?.merges ?? []
  return (
    <Card
      help="Artists and albums you’ve merged (right-click one in the library, then Merge with…). Unmerging splits them again, as the files say."
      title="Merged artists and albums"
    >
      {merges.isPending ? (
        <Spinner small />
      ) : merges.isError ? (
        <Notice tone="error">{errorMessage(merges.error)}</Notice>
      ) : (
        rows.length === 0 && <p className="text-sm text-muted">Nothing has been merged.</p>
      )}
      {back.isError && <Notice tone="error">{errorMessage(back.error)}</Notice>}
      <ul className="divide-y divide-border text-sm" aria-label="Merged artists and albums">
        {rows.map((m) => (
          <li key={m.id} className="flex items-center gap-3 py-2">
            <span className="min-w-0 flex-1">
              <span className="block truncate">
                {m.title} <span className="text-muted">into</span> {m.into_title}
              </span>
              <span className="block text-xs text-muted">
                {m.kind === 'artist' ? 'Artist' : 'Album'} · {formatRelative(m.created_at)}
              </span>
            </span>
            <Tooltip content="Unmerge">
              <button
                type="button"
                aria-label={`Unmerge ${m.title} from ${m.into_title}`}
                disabled={back.isPending}
                onClick={() => back.mutate(m.id)}
                className={iconButton}
              >
                <UndoIcon className="size-4" />
              </button>
            </Tooltip>
          </li>
        ))}
      </ul>
    </Card>
  )
}
