import { createContext, useContext, useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useLidarrAvailable, useLidarrStates, type LidarrAlbumState } from '../api/lidarr'
import { useMe, useSetPreferences } from '../api/hooks'
import {
  formatReleaseDate,
  useHideRelease,
  useMissingReleases,
  useNewReleases,
  type NewRelease,
  type Release,
  type ReleaseKind,
} from '../api/releases'
import { Artwork } from '../components/library'
import { HideToggle } from '../components/HideToggle'
import { DownloadIcon, LidarrBadge, LidarrDownloadDialog, LidarrMonitorButton } from '../components/LidarrDownload'
import { MusicRequestButton } from '../components/MusicRequestButton'
import { useMyRequests } from '../api/requests'
import { CoverSizeSwitch } from '../components/CoverSizeSwitch'
import { Segmented } from '../components/Segmented'
import { useRatingScale } from '../components/ratingScale'
import { Select } from '../components/Select'
import { Button, Card, Chip, Notice, Spinner } from '../components/ui'
import { fieldClass } from '../components/looks'
import { Tooltip } from '../components/Tooltip'
import { useLibrary } from '../components/useLibrary'
import { useCoverSize, type CoverSize } from '../coverSize'
import { formatCount } from '../format'

const KINDS: [ReleaseKind, string][] = [
  ['album', 'Albums'],
  ['ep', 'EPs'],
  ['single', 'Singles'],
  ['live', 'Live'],
  ['compilation', 'Compilations'],
  ['other', 'Other'],
]
const KIND_NAME: Record<ReleaseKind, string> = {
  album: 'Album',
  ep: 'EP',
  single: 'Single',
  live: 'Live',
  compilation: 'Compilation',
  other: 'Other',
}
/** Explore's three release pages: out lately, announced, and missing from the library. */
export type ReleasesPart = 'new' | 'upcoming' | 'missing'
type Settings = Required<Schemas['ReleaseSettings']>
const DEFAULT_SETTINGS: Settings = { kinds: ['album', 'ep'], follow_rating: 8, follow_top: 50 }

const RATINGS = [
  { value: 0, label: 'any rating (off)' },
  ...[4, 5, 6, 7, 8, 9, 10].map((r) => ({ value: r, label: `${Math.floor(r / 2)}${r % 2 ? '½' : ''} stars` })),
]
/** For someone who rates with likes: liked or not (any like counts, whatever stars it keeps). */
const LIKES = [
  { value: 0, label: 'none (off)' },
  { value: 6, label: 'liked' },
]
const TOPS = [0, 25, 50, 100, 200, 500, 1000].map((n) => ({ value: n, label: n === 0 ? 'none' : String(n) }))

/** Your Releases settings (saved on your account), and a way to change some of them. */
function useReleaseSettings(): [Settings, (patch: Partial<Settings>) => void] {
  const me = useMe()
  const save = useSetPreferences()
  const settings = { ...DEFAULT_SETTINGS, ...me.data?.preferences?.releases }
  return [settings, (patch) => save.mutate({ releases: { ...settings, ...patch } })]
}

/** A release group's cover (through Humpback, from the Cover Art Archive), or its initial. */
function Cover({ release }: { release: Release }) {
  const [failed, setFailed] = useState(false)
  const large = useContext(CoverSizeContext) === 'large'

  if (failed) {
    return (
      <div
        className="pop-art flex aspect-square w-full items-center justify-center rounded-lg bg-surface-2 font-display text-2xl font-bold text-muted"
        aria-hidden
      >
        {release.title.slice(0, 1)}
      </div>
    )
  }
  return (
    <img
      src={`/api/releases/${release.mbid}/cover${large ? '?size=500' : ''}`}
      alt=""
      loading="lazy"
      onError={() => setFailed(true)}
      className="pop-art aspect-square w-full rounded-lg bg-surface-2 object-cover"
    />
  )
}

/** Each album's state in Lidarr (when it's available), for the cards in a grid. */
const LidarrStates = createContext<Record<string, LidarrAlbumState> | null>(null)

/** Whether to ask Lidarr what it has: for admins, and for anyone who may request music. */
function useLidarrStatesOn(): boolean {
  const tools = useLidarrAvailable()
  const me = useMyRequests()
  return tools || Boolean(me.data?.lidarr && me.data.permission?.permission !== 'none')
}

function ReleaseCard({ release, libraryId, artist }: { release: Release; libraryId: number; artist?: NewRelease['artist'] }) {
  const hide = useHideRelease(libraryId)
  const lidarr = useContext(LidarrStates)
  const tools = useLidarrAvailable() // Lidarr's own buttons: admins'
  const state = lidarr?.[release.mbid]
  const out = !('upcoming' in release && release.upcoming)
  const [downloading, setDownloading] = useState(false)
  return (
    <li className={`min-w-0 ${release.hidden ? 'opacity-50' : ''}`}>
      <a
        href={`https://musicbrainz.org/release-group/${release.mbid}`}
        target="_blank"
        rel="noreferrer"
        className="group block"
        title="Open on MusicBrainz"
        data-no-out
      >
        <Cover release={release} />
        <p className="mt-1.5 flex min-w-0 items-baseline text-sm font-medium">
          <span className="truncate group-hover:underline">{release.title}</span>
          <span className="out-icon flex" aria-hidden />
        </p>
      </a>
      {artist && (
        <Link to={`/library/artists/${artist.item_key}`} className="block truncate text-xs hover:underline">
          {artist.name}
        </Link>
      )}
      <p className="truncate text-xs text-muted">
        {KIND_NAME[release.kind]} · {formatReleaseDate(release.first_release_date)}
      </p>
      <div className="mt-1 flex flex-wrap items-center gap-1.5">
        {release.in_library && (
          <Tooltip content="In your library">
            <span
              role="img"
              aria-label="In your library"
              tabIndex={0}
              className="inline-flex size-7 items-center justify-center rounded-full bg-ok/15 text-ok"
            >
              <svg viewBox="0 0 16 16" className="size-4" aria-hidden>
                <circle cx="8" cy="8" r="5.75" fill="none" stroke="currentColor" strokeWidth="1.5" />
                <circle cx="8" cy="8" r="1.5" fill="currentColor" />
              </svg>
            </span>
          </Tooltip>
        )}
        <LidarrBadge state={state} upcoming={!out} />
        {tools && !out && (state === 'absent' || state === 'unmonitored') && (
          <LidarrMonitorButton mbid={release.mbid} title={release.title} />
        )}
        {/* Everyone else asks for it (or adds it, within their limits). */}
        {!tools && !release.in_library && state !== 'downloaded' && state !== 'monitored' && (
          <MusicRequestButton
            item={{ kind: 'album', mbid: release.mbid, title: release.title, artist: artist?.name ?? null, release_kind: release.kind }}
          />
        )}
        {tools && out && !release.in_library && state !== 'downloaded' && (
          <Tooltip content="Download with Lidarr">
            <Button variant="ghost" size="xs" onClick={() => setDownloading(true)} aria-label={`Download ${release.title} with Lidarr`}>
              <DownloadIcon />
            </Button>
          </Tooltip>
        )}
        <HideToggle
          hidden={release.hidden}
          name={release.title}
          busy={hide.isPending}
          onToggle={() => hide.mutate({ mbid: release.mbid, hide: !release.hidden })}
        />
      </div>
      {downloading && (
        <LidarrDownloadDialog mbid={release.mbid} title={release.title} artist={artist?.name} onClose={() => setDownloading(false)} />
      )}
    </li>
  )
}

const GRIDS: Record<CoverSize, string> = {
  small: 'grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8',
  medium: 'grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6',
  large: 'grid grid-cols-1 gap-5 min-[420px]:grid-cols-2 md:grid-cols-3 lg:grid-cols-4',
}
const SIZE_KEY = 'releases-cover-size'
const CoverSizeContext = createContext<CoverSize>('medium')

const OUT_FILTER_KEY = 'releases-out-filter'

/** Out lately: all, or only what's not in the library (remembered in this browser). */
function useOutFilter(): ['all' | 'missing', (show: 'all' | 'missing') => void] {
  const [show, setShow] = useState<'all' | 'missing'>(() => {
    try {
      return localStorage.getItem(OUT_FILTER_KEY) === 'missing' ? 'missing' : 'all'
    } catch {
      return 'all'
    }
  })
  const change = (next: 'all' | 'missing') => {
    setShow(next)
    try {
      localStorage.setItem(OUT_FILTER_KEY, next)
    } catch {
      // private browsing: just for now
    }
  }
  return [show, change]
}

function useGrid(): string {
  return GRIDS[useContext(CoverSizeContext)]
}

/** Library → Explore → New releases, Upcoming releases, and Missing: what's new and coming from your artists, and what's missing from the library. */
export function ReleasesPage({ part = 'new' }: { part?: ReleasesPart }) {
  const { active, blocker } = useLibrary()
  const [params] = useSearchParams()
  const [settings, saveSettings] = useReleaseSettings()
  const kinds = settings.kinds.length ? settings.kinds : DEFAULT_SETTINGS.kinds
  const [includeHidden, setIncludeHidden] = useState(false)
  const [size, setSize] = useCoverSize(SIZE_KEY)
  // Saved on your account: the same kinds next time, on any device.
  const toggleKind = (kind: ReleaseKind) => {
    const next = kinds.includes(kind) ? kinds.filter((k) => k !== kind) : [...kinds, kind]
    if (next.length) saveSettings({ kinds: KINDS.map(([k]) => k).filter((k) => next.includes(k)) })
  }

  // The old address of Missing (Releases with ?view=missing).
  if (part === 'new' && params.get('view') === 'missing') return <Navigate to="/library/releases/missing" replace />
  if (blocker) return blocker
  const libraryId = active!.id
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Kinds of release">
          {KINDS.map(([kind, label]) => (
            <Chip key={kind} on={kinds.includes(kind)} onClick={() => toggleKind(kind)}>
              {label}
            </Chip>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-muted">
            <input type="checkbox" checked={includeHidden} onChange={(e) => setIncludeHidden(e.target.checked)} />
            Show hidden
          </label>
          <CoverSizeSwitch value={size} onChange={setSize} />
        </div>
      </div>
      <CoverSizeContext value={size}>
        {part !== 'missing' ? (
          <NewReleases
            libraryId={libraryId}
            part={part}
            kinds={kinds}
            includeHidden={includeHidden}
            settings={settings}
            onSettings={saveSettings}
          />
        ) : (
          <MissingReleases libraryId={libraryId} kinds={kinds} includeHidden={includeHidden} />
        )}
      </CoverSizeContext>
      <p className="text-xs text-muted">
        Releases come from MusicBrainz, by the artist’s MusicBrainz ID in the library. Each artist is looked up in the background: the ones
        you follow daily, the rest every two weeks.
      </p>
    </div>
  )
}

function Following({ settings, onSettings }: { settings: Settings; onSettings: (patch: Partial<Settings>) => void }) {
  const thumbs = useRatingScale().scale === 'thumbs'
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {thumbs ? (
        <>
          <span className="text-muted">Follow the artists you’ve</span>
          <Select
            size="sm"
            label="Follow the artists you’ve liked"
            value={settings.follow_rating > 0 ? 6 : 0}
            options={LIKES}
            onChange={(follow_rating) => onSettings({ follow_rating })}
          />
          <span className="text-muted">and your</span>
        </>
      ) : (
        <>
          <span className="text-muted">Follow artists you’ve rated</span>
          <Select
            size="sm"
            label="Follow artists rated at least"
            value={settings.follow_rating}
            options={RATINGS}
            onChange={(follow_rating) => onSettings({ follow_rating })}
          />
          <span className="text-muted">or more, and your</span>
        </>
      )}
      <Select
        size="sm"
        label="Follow your most played artists"
        value={settings.follow_top}
        options={TOPS}
        onChange={(follow_top) => onSettings({ follow_top })}
      />
      <span className="text-muted">most played</span>
    </div>
  )
}

function NewReleases({
  libraryId,
  part,
  kinds,
  includeHidden,
  settings,
  onSettings,
}: {
  libraryId: number
  /** New releases (out lately), or upcoming ones (announced). */
  part: 'new' | 'upcoming'
  kinds: ReleaseKind[]
  includeHidden: boolean
  settings: Settings
  onSettings: (patch: Partial<Settings>) => void
}) {
  const found = useNewReleases(libraryId, kinds, includeHidden, settings)
  const grid = useGrid()
  const [show, setShow] = useOutFilter()
  const lidarrOn = useLidarrStatesOn()
  const lidarr = useLidarrStates(
    (found.data?.items ?? []).map((r) => r.mbid),
    lidarrOn,
  )
  const followingControls = <Following settings={settings} onSettings={onSettings} />
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { items, following, following_with_mbid: withMbid, following_read: read, new_days } = found.data
  const followingRow = followingControls
  const reading = read < withMbid
  const upcoming = items.filter((r) => r.upcoming).reverse() // soonest first
  const out = items.filter((r) => !r.upcoming)
  const shown = show === 'missing' ? out.filter((r) => !r.in_library) : out
  if (following === 0) {
    return (
      <Card>
        {followingRow}
        <p className="mt-3 text-sm text-muted">
          You don’t follow any artists yet. Rate a few artists, listen for a while, or follow more of them above, and their new releases
          show up here.
        </p>
      </Card>
    )
  }
  return (
    <>
      {followingRow}
      {reading && (
        <Notice>
          Still reading releases from MusicBrainz: {formatCount(read)} of the {formatCount(withMbid)} artists you follow so far (a few
          hundred an hour). Their new releases show up here as they’re read.
        </Notice>
      )}
      {part === 'upcoming' && upcoming.length === 0 && (
        <Card>
          <p className="text-sm text-muted">
            {reading
              ? `Nothing announced yet from the ${formatCount(read)} artists read so far.`
              : `Nothing announced from the ${formatCount(following)} artists you follow.`}
          </p>
        </Card>
      )}
      {part === 'upcoming' && upcoming.length > 0 && (
        <Card title="Coming up">
          <LidarrStates value={lidarrOn ? (lidarr.data ?? {}) : null}>
            <ul className={grid}>
              {upcoming.map((r) => (
                <ReleaseCard key={r.mbid} release={r} artist={r.artist} libraryId={libraryId} />
              ))}
            </ul>
          </LidarrStates>
        </Card>
      )}
      {part === 'new' && (
        <Card
          title={`Out in the last ${new_days} days`}
          action={
            <Segmented
              label="Which albums"
              value={show}
              onChange={setShow}
              options={[
                ['all', 'All'],
                ['missing', 'Not in your library'],
              ]}
            />
          }
        >
          {out.length > 0 && shown.length === 0 ? (
            <p className="text-sm text-muted">You have everything that’s out lately.</p>
          ) : out.length === 0 ? (
            <p className="text-sm text-muted">
              {read === 0
                ? 'Nothing yet: none of the artists you follow have had their releases read.'
                : reading
                  ? `Nothing in the last ${new_days} days from the ${formatCount(read)} artists read so far.`
                  : `Nothing in the last ${new_days} days from the ${formatCount(following)} artists you follow.`}
            </p>
          ) : (
            <LidarrStates value={lidarrOn ? (lidarr.data ?? {}) : null}>
              <ul className={grid}>
                {shown.map((r) => (
                  <ReleaseCard key={r.mbid} release={r} artist={r.artist} libraryId={libraryId} />
                ))}
              </ul>
            </LidarrStates>
          )}
          <p className="mt-4 text-xs text-muted">
            Everything the {formatCount(following)} artists you follow have put out (of the kinds chosen above), including what you already
            have: that’s marked "In your library".
            {following > withMbid &&
              ` ${formatCount(following - withMbid)} of them have no MusicBrainz ID, so their releases can’t be looked up.`}
          </p>
        </Card>
      )}
    </>
  )
}

const KIND_PLURAL: Record<ReleaseKind, [string, string]> = {
  album: ['album', 'albums'],
  ep: ['EP', 'EPs'],
  single: ['single', 'singles'],
  live: ['live album', 'live albums'],
  compilation: ['compilation', 'compilations'],
  other: ['other', 'other'],
}

/** "11 albums, 2 EPs", in the order kinds are listed. */
function kindsText(releases: Release[]): string {
  return KINDS.map(([kind]) => [kind, releases.filter((r) => r.kind === kind).length] as const)
    .filter(([, n]) => n > 0)
    .map(([kind, n]) => `${formatCount(n)} ${KIND_PLURAL[kind][n === 1 ? 0 : 1]}`)
    .join(', ')
}

type MissingArtist = { item_key: number; name: string; thumb: string | null; releases: Release[] }

/** An artist and the releases the library doesn't have: one line until opened. */
function MissingArtistCard({
  libraryId,
  artist,
  open,
  onToggle,
}: {
  libraryId: number
  artist: MissingArtist
  open: boolean
  onToggle: () => void
}) {
  const panel = `missing-${artist.item_key}`
  const grid = useGrid()
  const lidarrOn = useLidarrStatesOn()
  const lidarr = useLidarrStates(open ? artist.releases.map((r) => r.mbid) : [], lidarrOn)
  return (
    <section className="pop-card rounded-2xl border border-border bg-surface">
      {/* A click anywhere on the row opens or closes it (the button stays, for the keyboard;
          the artist's link keeps its own click). */}
      <div
        className="group flex cursor-pointer items-center gap-3 p-4 sm:px-5"
        onClick={(e) => {
          if (!(e.target as HTMLElement).closest('a, button, input, select, textarea, label')) onToggle()
        }}
      >
        <Link to={`/library/artists/${artist.item_key}`} className="flex min-w-0 items-center gap-2 font-semibold hover:underline">
          <Artwork libraryId={libraryId} path={artist.thumb} title={artist.name} size={64} round className="size-8 shrink-0" />
          <span className="truncate">{artist.name}</span>
        </Link>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panel}
          aria-label={`${open ? 'Hide' : 'Show'} the ${formatCount(artist.releases.length)} missing from ${artist.name}`}
          onClick={onToggle}
          className="ml-auto flex min-w-0 items-center gap-2 rounded-lg px-2 py-1 text-right text-xs text-muted group-hover:bg-surface-2 group-hover:text-text hover:bg-surface-2 hover:text-text"
        >
          <span className="truncate">
            {formatCount(artist.releases.length)} missing
            <span className="hidden sm:inline"> · {kindsText(artist.releases)}</span>
          </span>
          <svg
            viewBox="0 0 20 20"
            className={`size-4 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            aria-hidden
          >
            <path d="M5 8l5 5 5-5" />
          </svg>
        </button>
      </div>
      {open && (
        <LidarrStates value={lidarrOn ? (lidarr.data ?? {}) : null}>
          <ul id={panel} className={`${grid} px-4 pb-4 sm:px-5 sm:pb-5`}>
            {artist.releases.map((r) => (
              <ReleaseCard key={r.mbid} release={r} libraryId={libraryId} />
            ))}
          </ul>
        </LidarrStates>
      )}
    </section>
  )
}

function MissingReleases({ libraryId, kinds, includeHidden }: { libraryId: number; kinds: ReleaseKind[]; includeHidden: boolean }) {
  const [q, setQ] = useState('')
  // Artists opened (all start closed).
  const [opened, setOpened] = useState<Set<number>>(() => new Set())
  const toggle = (key: number) =>
    setOpened((was) => {
      const next = new Set(was)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  const found = useMissingReleases(libraryId, kinds, q.trim(), includeHidden)
  const first = found.data?.pages[0]
  const artists = found.data?.pages.flatMap((p) => p.artists) ?? []
  const coverage = first?.coverage
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Find an artist"
          aria-label="Find an artist"
          className={`w-full max-w-xs ${fieldClass}`}
        />
        {first && (
          <p className="text-sm text-muted">
            {formatCount(first.total_artists)} {first.total_artists === 1 ? 'artist has' : 'artists have'} releases you don’t
          </p>
        )}
        {artists.length > 0 && (
          <div className="ml-auto flex gap-1">
            <Button variant="ghost" size="sm" onClick={() => setOpened(new Set(artists.map((a) => a.item_key)))}>
              Expand all
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setOpened(new Set())}>
              Collapse all
            </Button>
          </div>
        )}
      </div>
      {coverage && coverage.checked < coverage.with_mbid && (
        <Notice>
          Still reading releases from MusicBrainz: {formatCount(coverage.checked)} of {formatCount(coverage.with_mbid)} artists so far. A
          few hundred are looked up per hour.
        </Notice>
      )}
      {found.isPending ? (
        <Spinner />
      ) : found.isError ? (
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      ) : artists.length === 0 ? (
        <Card>
          <p className="text-sm text-muted">
            {q.trim() ? 'No missing releases for any artist with that name.' : 'Nothing missing. You have every release by this artist.'}
          </p>
        </Card>
      ) : (
        <>
          <div className="space-y-2">
            {artists.map((artist) => (
              <MissingArtistCard
                key={artist.item_key}
                libraryId={libraryId}
                artist={artist}
                open={opened.has(artist.item_key)}
                onToggle={() => toggle(artist.item_key)}
              />
            ))}
          </div>
          {found.hasNextPage && (
            <div className="flex justify-center">
              <Button busy={found.isFetchingNextPage} onClick={() => void found.fetchNextPage()}>
                More artists
              </Button>
            </div>
          )}
        </>
      )}
      {coverage && coverage.with_mbid < coverage.artists && (
        <p className="text-xs text-muted">
          {formatCount(coverage.artists - coverage.with_mbid)} of your {formatCount(coverage.artists)} artists have no MusicBrainz ID in
          their files' tags, so their releases can’t be looked up.
        </p>
      )}
    </>
  )
}
