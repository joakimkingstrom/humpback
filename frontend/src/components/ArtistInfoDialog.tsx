import { useState } from 'react'
import { useNavigate } from 'react-router'
import type { Schemas } from '../api/client'
import { imageUrl, useActiveLibrary, useArtist } from '../api/library'
import { formatCount, formatCountInText, formatDate } from '../format'
import { INFO_ICON } from '../player/quickMenu'
import { countryName } from '../places'
import { ArtistTags } from './ArtistTags'
import { useConfirm } from './Confirm'
import { Dialog } from './Dialog'
import { Rows, Section } from './InfoAbout'
import { Stars } from './library'
import { infoLink, infoRoundIcon, infoTab, pillClass } from './looks'
import { Tooltip } from './Tooltip'
import { Notice, Spinner } from './ui'

type Artist = Schemas['ArtistDetail']

/**
 * Info… in an artist's menu, like an album's: about them, their albums and who they sound
 * like (Info), and the tags about them in their files to edit (Tags: the server's owner).
 * Wide, their picture is beside it. Tags not saved yet are asked about before they'd be lost;
 * Save closes it.
 */
export function ArtistInfoDialog({ libraryId, artistKey, onClose }: { libraryId: number; artistKey: number; onClose: () => void }) {
  const artist = useArtist(libraryId, artistKey)
  const owner = useActiveLibrary().active?.is_owner === true
  const navigate = useNavigate()
  const [tab, setTab] = useState<'info' | 'tags'>('info')
  const [tagsOpened, setTagsOpened] = useState(false)
  const [unsaved, setUnsaved] = useState(0)
  const [ask, asking] = useConfirm()
  const guard = (then: () => void) =>
    unsaved
      ? ask({
          title: 'Leave without saving?',
          body: `You have ${formatCountInText(unsaved)} unsaved ${unsaved === 1 ? 'change' : 'changes'} to the tags. Leaving drops ${unsaved === 1 ? 'it' : 'them'}.`,
          yes: 'Leave without saving',
          no: 'Keep editing',
          danger: true,
          then,
        })
      : then()
  const close = () => guard(onClose)
  const open = (to: string) =>
    guard(() => {
      onClose()
      void navigate(to)
    })
  const a = artist.data
  const name = a?.title ?? 'Info'

  return (
    <Dialog
      bare
      blurPage
      title={`Artist info: ${name}`}
      onClose={close}
      panelClassName="relative h-[min(820px,92dvh)] w-full max-w-[1040px] overflow-hidden"
    >
      <div className="absolute right-3 top-3 z-10 flex gap-0.5">
        <button type="button" autoFocus aria-label="Close" onClick={close} className={infoRoundIcon}>
          <svg
            viewBox="0 0 24 24"
            className="size-[18px]"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            aria-hidden
          >
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>
      {artist.isPending ? (
        <div className="flex flex-1 items-center justify-center">
          <Spinner large />
        </div>
      ) : artist.isError || !a ? (
        <div className="p-6">
          <Notice tone="error">This artist can’t be found.</Notice>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1">
          <aside className="relative hidden w-[360px] shrink-0 flex-col gap-4 overflow-hidden border-r border-border bg-[radial-gradient(120%_80%_at_30%_0%,var(--color-surface-2),var(--color-surface)_70%)] px-7 pb-6 pt-7 lg:flex">
            <Tooltip content="Open the artist" className="self-start">
              <button
                type="button"
                aria-label={`Open the artist ${name}`}
                onClick={() => open(`/library/artists/${a.item_key}`)}
                className="rounded-xl"
              >
                <Picture libraryId={libraryId} artist={a} size="large" />
              </button>
            </Tooltip>
            <div className="grid gap-2.5 text-sm">
              <div>
                <h2 className="font-display text-xl font-semibold leading-tight">{name}</h2>
                <p className="text-muted">{byline(a)}</p>
              </div>
              <Facts artist={a} />
            </div>
          </aside>
          <div className="flex min-w-0 flex-1 flex-col">
            <div className="flex items-center gap-3.5 px-6 pr-24 pt-5 lg:hidden">
              <Picture libraryId={libraryId} artist={a} size="small" />
              <div className="min-w-0">
                <h2 className="truncate font-display text-xl font-semibold leading-tight">{name}</h2>
                <p className="truncate text-sm text-muted">{byline(a)}</p>
              </div>
            </div>
            <div role="tablist" aria-label="Info and tags" className="flex gap-6 border-b border-border px-6 pr-24 pt-3 lg:pt-4">
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'info'}
                onClick={() => setTab('info')}
                className={infoTab(tab === 'info')}
              >
                Info
              </button>
              {owner ? (
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === 'tags'}
                  onClick={() => {
                    setTab('tags')
                    setTagsOpened(true)
                  }}
                  className={infoTab(tab === 'tags')}
                >
                  Tags
                </button>
              ) : (
                <Tooltip content="Only the server’s owner can change the files’ tags.">
                  <button type="button" role="tab" aria-selected={false} aria-disabled className={infoTab(false)}>
                    Tags
                  </button>
                </Tooltip>
              )}
            </div>
            {tab === 'info' && <About artist={a} open={open} />}
            {owner && tagsOpened && (
              <div className={tab === 'tags' ? 'flex min-h-0 flex-1 flex-col' : 'hidden'}>
                <ArtistTags libraryId={libraryId} artistKey={a.item_key} name={a.title} onUnsaved={setUnsaved} onSaved={onClose} />
              </div>
            )}
          </div>
        </div>
      )}
      {asking}
    </Dialog>
  )
}

/** "Six albums · Sweden". */
const byline = (a: Artist) =>
  [`${formatCountInText(a.albums.length)} ${a.albums.length === 1 ? 'album' : 'albums'}`, a.country ? countryName(a.country) : null]
    .filter(Boolean)
    .join(' · ')
    .replace(/^./, (c) => c.toUpperCase())

/** An icon button that opens the artist's info panel (the artist's page). */
export function ArtistInfoButton({
  libraryId,
  artistKey,
  name,
  className,
}: {
  libraryId: number
  artistKey: number
  name: string
  className: string
}) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Tooltip content="Info">
        <button type="button" aria-label={`Info about ${name}`} onClick={() => setOpen(true)} className={className}>
          <svg
            viewBox="0 0 24 24"
            className="size-4"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d={INFO_ICON} />
          </svg>
        </button>
      </Tooltip>
      {open && <ArtistInfoDialog libraryId={libraryId} artistKey={artistKey} onClose={() => setOpen(false)} />}
    </>
  )
}

function Picture({ libraryId, artist, size }: { libraryId: number; artist: Artist; size: 'large' | 'small' }) {
  const src = imageUrl(libraryId, artist.thumb ?? artist.art, size === 'large' ? 600 : 128)
  const box = size === 'large' ? 'size-[220px] rounded-xl shadow-[0_12px_28px_rgb(0_0_0/0.4)]' : 'size-16 shrink-0 rounded-lg shadow-md'
  return src ? <img src={src} alt="" className={`${box} object-cover`} /> : <span aria-hidden className={`${box} block bg-surface-2`} />
}

/** The rating, the scrobbles and the genres, under the picture. */
function Facts({ artist }: { artist: Artist }) {
  const listens = artist.your_listens.listens
  const last = artist.your_listens.last_at
  const genres = artist.tags.filter((t) => t.kind === 'genre' || t.kind === 'style').slice(0, 4)
  return (
    <>
      <Stars rating={artist.user_rating} />
      {listens > 0 && (
        <p className="text-muted">
          {formatCount(listens)} {listens === 1 ? 'scrobble' : 'scrobbles'}
          {last ? ` · last on ${formatDate(last)}` : ''}
        </p>
      )}
      {genres.length > 0 && (
        <p className="flex flex-wrap gap-1.5">
          {genres.map((g) => (
            <span key={g.id} className={pillClass('accent')}>
              {g.name}
            </span>
          ))}
        </p>
      )}
    </>
  )
}

/** The Info tab: about them, where they're from, their albums, and who they sound like. */
function About({ artist, open }: { artist: Artist; open: (to: string) => void }) {
  const about = artist.about
  const albums = [...artist.albums].sort((x, y) => (x.year ?? 9999) - (y.year ?? 9999) || x.title.localeCompare(y.title))
  const similar = artist.similar.slice(0, 12)
  const styles = artist.tags.filter((t) => t.kind === 'genre' || t.kind === 'style').map((t) => t.name)
  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-6 pt-5 text-sm">
      <div className="grid gap-x-7 md:grid-cols-[1.35fr_1fr]">
        <div>
          <Section title="About">
            {about ? (
              <>
                <div className="space-y-2 leading-relaxed">
                  {about.text.split(/\n{2,}/).map((p, i) => (
                    <p key={i}>{p}</p>
                  ))}
                </div>
                <p className="mt-2 text-xs text-muted">
                  From{' '}
                  {about.url ? (
                    <a href={about.url} target="_blank" rel="noreferrer" className={infoLink}>
                      {about.source}
                    </a>
                  ) : (
                    about.source
                  )}
                  {about.licence ? ` · ${about.licence}` : ''}
                </p>
              </>
            ) : artist.about_looking ? (
              <p className="flex items-center gap-2 text-muted" role="status">
                <Spinner small /> Looking for a text about them…
              </p>
            ) : (
              <p className="text-muted">{artist.summary || 'Nothing written about them yet.'}</p>
            )}
          </Section>
          <Section title="Details">
            <Rows
              rows={[
                ['From', artist.country ? countryName(artist.country) : null],
                ['Genres', styles.join(', ')],
              ]}
            />
          </Section>
        </div>
        <div>
          {albums.length > 0 && (
            <Section title="Albums">
              <ol className="grid gap-1">
                {albums.map((al) => (
                  <li key={al.item_key} className="flex gap-3">
                    <span className="w-10 shrink-0 tabular-nums text-muted">{al.year ?? ''}</span>
                    <button type="button" onClick={() => open(`/library/albums/${al.item_key}`)} className={`${infoLink} min-w-0 truncate`}>
                      {al.title}
                    </button>
                  </li>
                ))}
              </ol>
            </Section>
          )}
          {similar.length > 0 && (
            <Section title="Sounds like">
              <ul className="grid gap-1">
                {similar.map((s) => (
                  <li key={s.name}>
                    {s.item_key ? (
                      <button type="button" onClick={() => open(`/library/artists/${s.item_key}`)} className={infoLink}>
                        {s.name}
                      </button>
                    ) : (
                      <span className="text-muted">{s.name}</span>
                    )}
                  </li>
                ))}
              </ul>
            </Section>
          )}
        </div>
      </div>
    </div>
  )
}
