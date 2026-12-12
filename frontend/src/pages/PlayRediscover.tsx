import { errorMessage, type Schemas } from '../api/client'
import { imageUrl } from '../api/library'
import { useRediscover } from '../api/stats'
import { MoreButton } from '../components/QuickMenu'
import { RateStars } from '../components/RateStars'
import { Tooltip } from '../components/Tooltip'
import { Notice, Spinner } from '../components/ui'
import { useLibraryServer } from '../components/useLibraryServer'
import { formatCount, formatDate } from '../format'
import { setItemRating, start, usePlayer } from '../player/engine'
import { menuProps, type MenuTarget } from '../player/quickMenu'
import { PlayRound } from './PlayPages'
import { stars } from './RediscoverPage'

type Song = Schemas['RediscoverSongOut']
type List = Schemas['RediscoverListOut']

/**
 * Play's Rediscover (the home widget's title leads here): the tracks worth finding again, to
 * play. Explore's page (History → Rediscover) is the one for putting ratings right: it has
 * the tracks played a lot and rated low too, and hiding.
 */
export function PlayRediscoverPage() {
  const { active, blocker } = useLibraryServer()
  if (blocker) return blocker
  return <Lists libraryId={active!.id} />
}

function Lists({ libraryId }: { libraryId: number }) {
  const found = useRediscover(libraryId)
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const r = found.data
  const loved = stars(r.loved)
  return (
    <div className="space-y-8">
      <div>
        <h1 className="font-display text-3xl font-bold tracking-tight">Rediscover</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">Tracks you rated highly and haven&rsquo;t been playing.</p>
      </div>
      <Tracks
        libraryId={libraryId}
        title="Forgotten favourites"
        intro={`Rated ${loved} or more, but not played for a year.`}
        list={r.forgotten}
        empty="None: you keep coming back to the tracks you love."
      />
      <Tracks
        libraryId={libraryId}
        title="Loved but hardly played"
        intro={`Rated ${loved} or more, played ${r.hardly_played === 1 ? 'once' : `${r.hardly_played} times`} at most.`}
        list={r.unplayed}
        empty="None: the tracks you rate highly get played."
      />
    </div>
  )
}

function Tracks({ libraryId, title, intro, list, empty }: { libraryId: number; title: string; intro: string; list: List; empty: string }) {
  const player = usePlayer()
  const keys = list.items.map((s) => s.rating_key)
  const nowKey = player.libraryId === libraryId ? player.items[player.index]?.rating_key : null
  const play = (from?: number, shuffle = false) =>
    void start(libraryId, { kind: 'songs', rating_keys: keys, start_rating_key: from, shuffle }, title)
  return (
    <section className="space-y-3" aria-label={title}>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h2 className="font-display text-lg font-semibold">{title}</h2>
          <p className="text-sm text-muted">
            {intro}
            {list.total > list.items.length && ` The first ${formatCount(list.items.length)} of ${formatCount(list.total)}.`}
          </p>
        </div>
        {keys.length > 0 && (
          <div className="flex items-center gap-2">
            <Tooltip content="Shuffle">
              <button
                type="button"
                aria-label={`Shuffle ${title}`}
                onClick={() => play(undefined, true)}
                className="flex size-10 items-center justify-center rounded-full bg-surface-2 text-text transition-transform hover:scale-105"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="size-[18px]"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden
                >
                  <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
                </svg>
              </button>
            </Tooltip>
            <PlayRound label={`Play ${title}`} onClick={() => play()} />
          </div>
        )}
      </div>
      {keys.length === 0 ? (
        <p className="text-sm text-muted">{empty}</p>
      ) : (
        <ol className="divide-y divide-border">
          {list.items.map((s, i) => (
            <Row
              key={s.rating_key}
              libraryId={libraryId}
              song={s}
              index={i}
              now={nowKey === s.rating_key}
              songs={keys}
              onPlay={() => play(s.rating_key)}
            />
          ))}
        </ol>
      )}
    </section>
  )
}

function Row({
  libraryId,
  song: s,
  index,
  now,
  songs,
  onPlay,
}: {
  libraryId: number
  song: Song
  index: number
  now: boolean
  songs: number[]
  onPlay: () => void
}) {
  const target: MenuTarget = {
    kind: 'song',
    libraryId,
    key: s.rating_key,
    title: s.title,
    artist: s.artist,
    album: s.album,
    albumKey: s.album_rating_key,
    artistKey: s.artist_rating_key,
    thumb: s.thumb,
    songs,
  }
  const plays = `${formatCount(s.plays)} ${s.plays === 1 ? 'play' : 'plays'}`
  return (
    <li className="group flex items-center gap-3 py-2" {...menuProps(target)}>
      <button
        type="button"
        data-click="play"
        onClick={onPlay}
        aria-label={`Play ${s.title}`}
        className="flex min-w-0 flex-1 items-center gap-3 text-left text-sm"
      >
        <span className="w-6 shrink-0 text-right text-xs text-muted tabular-nums">{index + 1}</span>
        <img
          src={imageUrl(libraryId, s.thumb, 96) ?? undefined}
          alt=""
          className="size-10 shrink-0 rounded bg-surface-2 object-cover"
          loading="lazy"
        />
        <span className="min-w-0">
          <span className={`block truncate font-medium ${now ? 'text-accent' : ''}`}>{s.title}</span>
          <span className="block truncate text-xs text-muted">{[s.artist, s.album].filter(Boolean).join(' · ')}</span>
        </span>
      </button>
      <span className="hidden shrink-0 text-right text-xs text-muted tabular-nums sm:block">
        {plays}
        <span className="block">{s.last_played_at ? `last ${formatDate(s.last_played_at)}` : 'never played'}</span>
      </span>
      <RateStars
        libraryId={libraryId}
        ratingKey={s.rating_key}
        value={s.rating}
        label={`Rate ${s.title}`}
        size="size-3.5"
        onRated={(r) => setItemRating(s.rating_key, r)}
      />
      <MoreButton target={target} className="opacity-0 group-hover:opacity-100 focus-visible:opacity-100" />
    </li>
  )
}
