import { usePluginsInUse } from '../api/plugins'
import { useDeferredValue, useEffect, useId, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { useActiveLibrary } from '../api/library'
import {
  useCalendarAddress,
  useAddLiveFeed,
  useForgetLiveSettings,
  useListenedCount,
  useLiveSettings,
  useLiveShows,
  usePlaces,
  useLiveFeeds,
  useRefreshLive,
  useRemoveLiveFeed,
  useNewCalendarAddress,
  useSaveLiveSettings,
  type LiveSettings,
  type LiveShow,
  type Place,
} from '../api/live'
import { Slider } from '../components/controls'
import { Select } from '../components/Select'
import { DataThistleLogo } from '../components/DataThistleLogo'
import { Button, Card, Chip, Notice, Spinner } from '../components/ui'
import { buttonClass, fieldClass, fieldFrame } from '../components/looks'
import { formatRelative } from '../format'
import { describePeriod, followCount, localDate } from '../live'
import { GigRow } from '../components/GigRow'
import { GigSharingCard } from '../components/GigSharingCard'
import { useConfirm } from '../components/Confirm'

const DISTANCES = [25, 50, 100, 200, 500, 1000]
type Range = 'all' | '30' | '90' | 'new' | 'starred' | 'tickets'
const RANGES: [Range, string][] = [
  ['all', 'Any time'],
  ['30', 'Next 30 days'],
  ['90', 'Next 3 months'],
  ['new', 'New'],
  ['starred', '★ Starred'],
  ['tickets', '🎟 Got tickets'],
]

function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

export function LivePage() {
  const settings = useLiveSettings()
  const [editing, setEditing] = useState(false)
  return (
    <>
      {settings.isPending ? (
        <Spinner />
      ) : settings.isError ? (
        <Notice tone="error">{errorMessage(settings.error)}</Notice>
      ) : !settings.data.place_name || editing ? (
        <div className="max-w-xl">
          <SetupCard
            settings={settings.data}
            onDone={() => setEditing(false)}
            onCancel={settings.data.place_name ? () => setEditing(false) : undefined}
          />
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
          <Shows settings={settings.data} />
          <div className="order-first space-y-4 lg:order-none">
            <Summary settings={settings.data} onEdit={() => setEditing(true)} />
            <GigSharingCard />
            <CalendarCard />
            <FeedsCard />
          </div>
        </div>
      )}
    </>
  )
}

function SourceMissing() {
  const me = useMe()
  return (
    <Notice tone="warn">
      Upcoming gigs need a JamBase or Ticketmaster API key, or a calendar link of your own.{' '}
      {me.data?.is_admin ? (
        <>
          Add one in{' '}
          <Link to="/settings/common/services" className="underline">
            Settings → Services
          </Link>
          .
        </>
      ) : (
        'Ask an admin to add one.'
      )}
    </Notice>
  )
}

function Summary({ settings, onEdit }: { settings: LiveSettings; onEdit: () => void }) {
  const refresh = useRefreshLive()
  const busy = settings.refresh_status === 'queued' || settings.refresh_status === 'running'
  return (
    <Card>
      <div className="space-y-3 text-sm">
        <p>
          Within <strong>{settings.radius_km} km</strong> of <strong>{settings.place_name}</strong>, for your top {settings.top_percent}% of{' '}
          {describePeriod(settings.period_months)} ({settings.followed_artists} of {settings.listened_artists} artists you’ve played)
        </p>
        <p className="text-muted" aria-live="polite">
          {busy
            ? 'Looking up gigs…'
            : settings.refreshed_at
              ? `Updated ${formatRelative(settings.refreshed_at)}. Gigs are updated about once a day.`
              : 'Not updated yet.'}
        </p>
        {settings.refresh_status === 'failed' && settings.refresh_error && <Notice tone="warn">{settings.refresh_error}</Notice>}
        {settings.datathistle_error && <Notice tone="warn">Data Thistle: {settings.datathistle_error}</Notice>}
        {!settings.source_ready && <SourceMissing />}
        <div className="flex flex-wrap gap-2">
          <Button onClick={onEdit}>Change</Button>
          <Button
            variant="ghost"
            busy={refresh.isPending}
            disabled={busy || !settings.source_ready || Boolean(settings.refresh_available_at)}
            onClick={() => refresh.mutate()}
          >
            Refresh
          </Button>
        </div>
        {settings.refresh_available_at && !busy && (
          <p className="text-xs text-muted">You can refresh again {formatRelative(settings.refresh_available_at)}.</p>
        )}
        {refresh.isError && <Notice tone="error">{errorMessage(refresh.error)}</Notice>}
      </div>
    </Card>
  )
}

function SetupCard({ settings, onDone, onCancel }: { settings: LiveSettings; onDone: () => void; onCancel?: () => void }) {
  const save = useSaveLiveSettings()
  const forget = useForgetLiveSettings()
  const [ask, asking] = useConfirm()
  const [place, setPlace] = useState<Place | null>(
    settings.place_name && settings.latitude != null && settings.longitude != null
      ? { name: settings.place_name, latitude: settings.latitude, longitude: settings.longitude, country: null }
      : null,
  )
  const [query, setQuery] = useState('')
  const [radius, setRadius] = useState(settings.radius_km)
  const [percent, setPercent] = useState(settings.top_percent)
  const saved = settings.period_months
  const [periodMode, setPeriodMode] = useState<'all' | 'past'>(saved ? 'past' : 'all')
  const [periodUnit, setPeriodUnit] = useState<'months' | 'years'>(saved && saved % 12 !== 0 ? 'months' : 'years')
  const [periodCount, setPeriodCount] = useState(saved ? (saved % 12 === 0 ? saved / 12 : saved) : 1)
  const periodMonths =
    periodMode === 'all' ? null : Math.max(1, Math.min(600, Math.round(periodCount || 1) * (periodUnit === 'years' ? 12 : 1)))
  const listenedNow = useListenedCount(periodMonths)
  const listened = listenedNow.data?.listened_artists ?? settings.listened_artists
  const periodId = useId()
  const [locating, setLocating] = useState(false)
  const [locateError, setLocateError] = useState<string | null>(null)
  const q = useDeferredValue(query.trim())
  const places = usePlaces(q)
  const distanceId = useId()
  const following = followCount(listened, percent)

  const useMyLocation = () => {
    if (!navigator.geolocation) {
      setLocateError('This browser can’t share your location.')
      return
    }
    setLocating(true)
    setLocateError(null)
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false)
        // About a kilometre is precise enough, and that's all that's stored.
        const round = (v: number) => Math.round(v * 100) / 100
        setPlace({ name: 'My location', latitude: round(pos.coords.latitude), longitude: round(pos.coords.longitude), country: null })
        setQuery('')
      },
      () => {
        setLocating(false)
        setLocateError('Your location isn’t available. Search for a place instead.')
      },
      { timeout: 15000, maximumAge: 600000 },
    )
  }

  return (
    <Card help="Only the place is stored, and it’s only used to find gigs (about once a day)." title="Where are you?">
      <div className="space-y-4">
        {!settings.source_ready && <SourceMissing />}
        <div className="space-y-2">
          {place ? (
            <div className="flex items-center justify-between gap-2 rounded-lg bg-surface-2 px-3 py-2 text-sm">
              <span>
                <span className="font-medium">{place.name}</span>
              </span>
              <button type="button" className="text-xs text-accent underline" onClick={() => setPlace(null)}>
                Change location
              </button>
            </div>
          ) : (
            <>
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search for a city"
                aria-label="Search for a city"
                className={`w-full ${fieldClass}`}
              />
              {q.length >= 2 &&
                (places.isPending ? (
                  <Spinner small />
                ) : places.isError ? (
                  <Notice tone="error">{errorMessage(places.error)}</Notice>
                ) : places.data.length === 0 ? (
                  <p className="text-sm text-muted">No places found.</p>
                ) : (
                  <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border" aria-label="Places">
                    {places.data.map((p) => (
                      <li key={`${p.latitude},${p.longitude}`}>
                        <button type="button" className="w-full px-3 py-2 text-left text-sm hover:bg-surface-2" onClick={() => setPlace(p)}>
                          {p.name}
                        </button>
                      </li>
                    ))}
                  </ul>
                ))}
              <Button variant="ghost" busy={locating} onClick={useMyLocation}>
                Use my location
              </Button>
              {locateError && <p className="text-xs text-danger">{locateError}</p>}
            </>
          )}
        </div>

        <div className="space-y-1">
          <span id={distanceId} className="block text-sm">
            Distance
          </span>
          <Select
            labelledBy={distanceId}
            value={radius}
            options={(DISTANCES.includes(radius) ? DISTANCES : [...DISTANCES, radius].sort((a, b) => a - b)).map((d) => ({
              value: d,
              label: `${d} km`,
            }))}
            onChange={setRadius}
          />
        </div>

        <div className="space-y-1">
          <span id={periodId} className="block text-sm">
            Most played over
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              labelledBy={periodId}
              value={periodMode}
              options={[
                { value: 'all', label: 'All time' },
                { value: 'past', label: 'The past…' },
              ]}
              onChange={setPeriodMode}
            />
            {periodMode === 'past' && (
              <>
                <input
                  type="number"
                  min={1}
                  max={periodUnit === 'years' ? 50 : 600}
                  value={periodCount}
                  onChange={(e) => setPeriodCount(Number(e.target.value))}
                  aria-label="How many"
                  className={`w-20 ${fieldClass} tabular-nums`}
                />
                <Select
                  label="Months or years"
                  value={periodUnit}
                  options={[
                    { value: 'months', label: periodCount === 1 ? 'month' : 'months' },
                    { value: 'years', label: periodCount === 1 ? 'year' : 'years' },
                  ]}
                  onChange={setPeriodUnit}
                />
              </>
            )}
          </div>
        </div>

        <div className="space-y-1">
          <Slider label="Artists to follow" value={percent} min={1} max={100} step={1} format={(v) => `Top ${v}%`} onChange={setPercent} />
          <p className="text-xs text-muted">
            {listened === 0
              ? periodMode === 'all'
                ? 'You haven’t played any artists yet. Gigs are found for the artists you play.'
                : `You haven’t played any artists in ${describePeriod(periodMonths)}.`
              : `Your ${following} most played of the ${listened} artists you’ve played in ${describePeriod(periodMonths)}.${
                  following > 150
                    ? ' Following many artists uses more of the shared JamBase allowance, so gigs are refreshed less often.'
                    : ''
                }`}
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            variant="primary"
            disabled={!place}
            busy={save.isPending}
            onClick={() =>
              place &&
              save.mutate(
                {
                  place_name: place.name,
                  latitude: place.latitude,
                  longitude: place.longitude,
                  radius_km: radius,
                  top_percent: percent,
                  period_months: periodMonths,
                },
                { onSuccess: onDone },
              )
            }
          >
            Save
          </Button>
          {onCancel && (
            <Button variant="ghost" onClick={onCancel}>
              Cancel
            </Button>
          )}
          {settings.place_name && (
            <Button
              variant="ghost"
              busy={forget.isPending}
              onClick={() =>
                ask({
                  title: 'Forget your location?',
                  body: 'Your location, the gigs found near it, and your starred gigs are all removed.',
                  yes: 'Forget my location',
                  danger: true,
                  then: () => forget.mutate(undefined, { onSuccess: onDone }),
                })
              }
            >
              Forget my location
            </Button>
          )}
          {asking}
        </div>
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
      </div>
    </Card>
  )
}

function Shows({ settings }: { settings: LiveSettings }) {
  const gigPlugins = (usePluginsInUse().data ?? []).filter((p) => p.kind === 'gigs')
  const [artist, setArtist] = useState('')
  const [venue, setVenue] = useState('')
  // ?show=new (the bell's "new gigs" link) opens on the new ones, also when already here.
  const [params] = useSearchParams()
  const asked = params.get('show') === 'new' ? 'new' : null
  const [followed, setFollowed] = useState(asked)
  const [range, setRange] = useState<Range>(asked ?? 'all')
  const [to, setTo] = useState<string | undefined>(undefined)
  if (asked !== followed) {
    setFollowed(asked)
    if (asked) {
      setRange(asked)
      setTo(undefined)
    }
  }
  const chooseRange = (key: Range) => {
    setRange(key)
    if (key === 'all' || key === 'starred' || key === 'tickets' || key === 'new') return setTo(undefined)
    const d = new Date()
    d.setDate(d.getDate() + Number(key))
    setTo(isoDate(d))
  }
  const busy = settings.refresh_status === 'queued' || settings.refresh_status === 'running'
  // A Data Thistle lookup runs in the background when the tab is opened: look again for a bit.
  const [opened] = useState(() => Date.now())
  const dtPending =
    settings.sources.includes('datathistle') && settings.datathistle_at != null && Date.parse(settings.datathistle_at) > opened - 60_000
  const [watching, setWatching] = useState(true)
  useEffect(() => {
    const stop = setTimeout(() => setWatching(false), 60_000)
    return () => clearTimeout(stop)
  }, [])
  const shows = useLiveShows(
    { artist, venue, to, starred: range === 'starred', tickets: range === 'tickets', new: range === 'new' },
    busy || (dtPending && watching),
  )
  const { active } = useActiveLibrary()
  const artistId = useId()
  const venueId = useId()

  const months = useMemo(() => {
    const groups: [string, LiveShow[]][] = []
    for (const show of shows.data?.shows ?? []) {
      const label = localDate(show.start_date).toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
      const last = groups.at(-1)
      if (last?.[0] === label) last[1].push(show)
      else groups.push([label, [show]])
    }
    return groups
  }, [shows.data])

  if (shows.isPending) return <Spinner />
  if (shows.isError) return <Notice tone="error">{errorMessage(shows.error)}</Notice>
  const artists = shows.data.artists
  const venues = shows.data.venues
  return (
    <div className="min-w-0 space-y-4">
      {/* Kept while any filter is on, even one nothing matches, so it can be turned off again. */}
      {(artists.length > 0 || artist || venue || range !== 'all') && (
        <div className="flex flex-wrap items-center gap-2">
          <span id={artistId} className="sr-only">
            Artist
          </span>
          <Select
            labelledBy={artistId}
            value={artist}
            options={[
              { value: '', label: 'All artists' },
              ...(artist && !artists.some((a) => a.name === artist) ? [{ value: artist, label: artist }] : []),
              ...artists.map((a) => ({ value: a.name, label: `${a.name} (${a.shows})` })),
            ]}
            onChange={setArtist}
          />
          <span id={venueId} className="sr-only">
            Venue
          </span>
          <Select
            labelledBy={venueId}
            value={venue}
            options={[
              { value: '', label: 'All venues' },
              ...(venue && !venues.some((v) => v.name === venue) ? [{ value: venue, label: venue }] : []),
              ...venues.map((v) => ({ value: v.name, label: `${v.name}${v.city ? `, ${v.city}` : ''} (${v.shows})` })),
            ]}
            onChange={setVenue}
          />
          {artist && (
            <a
              href={`https://www.songkick.com/search?type=artists&query=${encodeURIComponent(artist)}`}
              target="_blank"
              rel="noopener noreferrer"
              className="text-xs text-muted underline hover:text-accent"
            >
              Find {artist} on Songkick
            </a>
          )}
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="When">
            {RANGES.map(([key, label]) => (
              <Chip key={key} on={range === key} onClick={() => chooseRange(key)}>
                {label}
              </Chip>
            ))}
          </div>
        </div>
      )}

      {shows.data.shows.length === 0 ? (
        busy ? (
          <p className="text-sm text-muted">Looking up gigs…</p>
        ) : settings.refreshed_at ? (
          <Card>
            <p className="text-sm text-muted">
              {range === 'starred'
                ? 'No starred gigs yet. Star a gig to keep it and add it to your calendar.'
                : range === 'tickets'
                  ? 'No gigs with tickets yet. Choose “I’ve got a ticket” on a gig once you have one.'
                  : range === 'new'
                    ? 'Nothing new this past week. New gigs are shown here for a week after they’re found.'
                    : artist || venue || range !== 'all'
                      ? 'No gigs match these filters.'
                      : `No upcoming gigs within ${settings.radius_km} km by your top ${settings.followed_artists} artists. Try a larger distance or more artists.`}
            </p>
          </Card>
        ) : null
      ) : (
        months.map(([label, list]) => (
          <section key={label} className="space-y-2">
            <h2 className="text-sm font-semibold text-muted">{label}</h2>
            <ul className="divide-y divide-border overflow-hidden pop-card rounded-2xl border border-border bg-surface">
              {list.map((show) => (
                <GigRow key={show.id} show={show} libraryId={active?.id ?? null} />
              ))}
            </ul>
          </section>
        ))
      )}

      <HiddenGigs shows={shows.data.hidden ?? []} libraryId={active?.id ?? null} />

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-muted">
        {settings.sources.includes('jambase') && (
          <a href="https://www.jambase.com" target="_blank" rel="nofollow noopener noreferrer" className="underline">
            Powered by JamBase
          </a>
        )}
        {settings.sources.includes('ticketmaster') && (
          <a href="https://www.ticketmaster.com" target="_blank" rel="nofollow noopener noreferrer" className="underline">
            Gigs also from Ticketmaster
          </a>
        )}
        {gigPlugins.map((p) =>
          p.homepage ? (
            <a key={p.id} href={p.homepage} target="_blank" rel="nofollow noopener noreferrer" className="underline">
              {p.attribution}
            </a>
          ) : (
            <span key={p.id}>{p.attribution}</span>
          ),
        )}
        {settings.sources.includes('datathistle') && (
          <span className="ml-auto flex items-center gap-3">
            <a href="https://www.datathistle.com/update/event-listing/" target="_blank" rel="noopener noreferrer" className="underline">
              Add or update an event
            </a>
            <a href="https://www.datathistle.com/" target="_blank" rel="noopener noreferrer" title="Listings from Data Thistle">
              <DataThistleLogo className="h-7 w-auto text-text" />
            </a>
          </span>
        )}
      </div>
    </div>
  )
}

/** The gigs you hid, folded away at the bottom, each with Unhide. */
function HiddenGigs({ shows, libraryId }: { shows: LiveShow[]; libraryId: number | null }) {
  const [open, setOpen] = useState(false)
  if (shows.length === 0) return null
  return (
    <section className="space-y-2">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-text"
      >
        <svg
          viewBox="0 0 16 16"
          className={`size-3 transition-transform ${open ? 'rotate-90' : ''}`}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M6 4l4 4-4 4" />
        </svg>
        Hidden ({shows.length})
      </button>
      {open && (
        <ul
          className="divide-y divide-border overflow-hidden pop-card rounded-2xl border border-border bg-surface opacity-80"
          aria-label="Hidden gigs"
        >
          {shows.map((show) => (
            <GigRow key={show.id} show={show} libraryId={libraryId} />
          ))}
        </ul>
      )}
    </section>
  )
}

/** The private calendar of starred shows, to subscribe to in a calendar app. Its address is
 * only shown when it's made (the server keeps just a hash of it). */
function CalendarCard() {
  const status = useCalendarAddress()
  const make = useNewCalendarAddress()
  const [ask, asking] = useConfirm()
  const [copied, setCopied] = useState(false)
  const url = make.data?.url
  const made = status.data?.created_at
  return (
    <Card
      help="Star gigs (☆) to keep them and add them to a calendar. Subscribe once in Apple Calendar, Google Calendar, or Outlook, and it stays up to date automatically."
      title="Your calendar"
    >
      <div className="space-y-3 text-sm">
        {status.isPending ? (
          <Spinner small />
        ) : status.isError ? (
          <Notice tone="error">{errorMessage(status.error)}</Notice>
        ) : url ? (
          <div className="space-y-2">
            <input
              readOnly
              value={url}
              aria-label="Calendar address"
              onFocus={(e) => e.currentTarget.select()}
              className={`w-full ${fieldFrame} px-3 py-2 font-mono text-xs`}
            />
            <div className="flex flex-wrap gap-2">
              <a href={url.replace(/^https?:/, 'webcal:')} className={buttonClass('primary', 'sm')}>
                Subscribe
              </a>
              <Button
                onClick={() =>
                  navigator.clipboard?.writeText(url).then(
                    () => setCopied(true),
                    () => setCopied(false),
                  )
                }
              >
                {copied ? 'Copied' : 'Copy'}
              </Button>
            </div>
            <Notice tone="warn">Subscribe or copy it now. It’s only shown once.</Notice>
            <p className="text-xs text-muted">
              Anyone with this address can see your starred gigs. In Google Calendar: Other calendars → From URL.
            </p>
          </div>
        ) : status.data?.exists ? (
          <div className="space-y-2">
            <p>
              You have a calendar address{made ? `, created ${new Date(made).toLocaleDateString(undefined, { dateStyle: 'medium' })}` : ''}.
              It’s only shown when it’s created. If you’ve lost it, create a new one.
            </p>
            {make.isError && <Notice tone="error">{errorMessage(make.error)}</Notice>}
            <Button
              busy={make.isPending}
              onClick={() =>
                ask({
                  title: 'Create a new address?',
                  body: 'The old address stops working.',
                  yes: 'New address',
                  then: () => make.mutate(),
                })
              }
            >
              New address
            </Button>
            {asking}
          </div>
        ) : (
          <div className="space-y-2">
            {make.isError && <Notice tone="error">{errorMessage(make.error)}</Notice>}
            <Button busy={make.isPending} onClick={() => make.mutate()}>
              Create calendar address
            </Button>
          </div>
        )}
      </div>
    </Card>
  )
}

/** Calendar links (iCal) whose shows are listed too: Songkick's calendar export, or any. */
function FeedsCard() {
  const feeds = useLiveFeeds()
  const add = useAddLiveFeed()
  const remove = useRemoveLiveFeed()
  const [url, setUrl] = useState('')
  const valid = /^(https?|webcal):\/\/\S+$/i.test(url.trim())
  return (
    <Card
      help="Add a calendar link to list its gigs here too, such as your Songkick calendar’s export link. It’s checked along with the other sources."
      title="Calendar links"
    >
      <div className="space-y-3 text-sm">
        {feeds.isPending ? (
          <Spinner small />
        ) : feeds.isError ? (
          <Notice tone="error">{errorMessage(feeds.error)}</Notice>
        ) : (
          feeds.data.length > 0 && (
            <ul className="space-y-2" aria-label="Calendar links">
              {feeds.data.map((f) => (
                <li key={f.id} className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{f.name ?? f.host}</p>
                    <p className="text-xs text-muted">
                      {f.error
                        ? f.error
                        : f.fetched_at
                          ? `${f.show_count ?? 0} upcoming · updated ${formatRelative(f.fetched_at)}`
                          : 'Not updated yet'}
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    busy={remove.isPending && remove.variables === f.id}
                    onClick={() => remove.mutate(f.id)}
                    aria-label={`Remove ${f.name ?? f.host}`}
                  >
                    Remove
                  </Button>
                </li>
              ))}
            </ul>
          )
        )}
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (valid) add.mutate(url.trim(), { onSuccess: () => setUrl('') })
          }}
        >
          <input
            type="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="webcal://… or https://….ics"
            aria-label="Calendar link"
            className={`w-full ${fieldClass}`}
          />
          <Button type="submit" disabled={!valid} busy={add.isPending}>
            Add link
          </Button>
        </form>
        {add.isError && <Notice tone="error">{errorMessage(add.error)}</Notice>}
      </div>
    </Card>
  )
}
