import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { imageUrl } from '../api/library'
import { useMe, useSetPreferences } from '../api/hooks'
import { useToday } from '../api/today'
import { Switch } from './Switch'
import { Notice, Spinner } from './ui'

type Chart = 'billboard' | 'uk' | 'se'
type LibraryItem = Schemas['TodayLibraryOut']
type WorldItem = Schemas['TodayWorldOut']

const CHARTS: { id: Chart; name: string; short: string }[] = [
  { id: 'billboard', name: 'Billboard Hot 100', short: 'Hot 100' },
  { id: 'uk', name: 'UK Singles Chart', short: 'UK' },
  { id: 'se', name: 'Sverigetopplistan', short: 'Sverigetopplistan' },
]
const SHORT = Object.fromEntries(CHARTS.map((c) => [c.id, c.short])) as Record<string, string>

const SAID: Record<LibraryItem['kind'], string> = {
  album: 'Out',
  born: 'Born',
  died: 'Died',
  formed: 'Formed',
  split: 'Split',
}

function Heading({ children }: { children: ReactNode }) {
  return <h3 className="mb-1 mt-3 px-1.5 text-xs font-semibold uppercase tracking-wide text-muted first:mt-0">{children}</h3>
}

/** The year, at the left (`again`: the same as the line above's, so left blank). */
function Year({ year, again = false }: { year: number; again?: boolean }) {
  return (
    <span
      className={`w-10 shrink-0 pt-px text-sm font-semibold tabular-nums text-muted ${again ? 'invisible' : ''}`}
      aria-hidden={again || undefined}
    >
      {year}
    </span>
  )
}

/** One of your library's: the album or artist, what happened and how long ago (round
 * anniversaries in the accent). */
function Mine({ serverId, item }: { serverId: number; item: LibraryItem }) {
  const album = item.kind === 'album'
  const round = item.years % 10 === 0
  return (
    <li>
      <Link
        to={album ? `/library/albums/${item.rating_key}` : `/library/artists/${item.rating_key}`}
        className="flex items-center gap-3 rounded-lg p-1.5 hover:bg-surface-2"
      >
        <img
          src={imageUrl(serverId, item.thumb, 96) ?? undefined}
          alt=""
          loading="lazy"
          className={`size-10 shrink-0 bg-surface-2 object-cover ${album ? 'rounded' : 'rounded-full'}`}
        />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{item.title}</span>
          <span className="block truncate text-xs text-muted">
            {[album ? item.artist : null, `${SAID[item.kind]} ${item.year}`].filter(Boolean).join(' · ')}
          </span>
        </span>
        <span
          className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium tabular-nums ${round ? 'bg-accent/15 text-accent' : 'bg-surface-2 text-muted'}`}
        >
          {item.years} {item.years === 1 ? 'year' : 'years'}
        </span>
      </Link>
    </li>
  )
}

/** One of music's: its year, then what (a link to its Wikipedia page, when there's one). */
function World({ item, again, children }: { item: WorldItem; again?: boolean; children: ReactNode }) {
  const body = (
    <>
      <Year year={item.year} again={again} />
      <span className="min-w-0 flex-1 text-sm">{children}</span>
    </>
  )
  return (
    <li>
      {item.link ? (
        <a href={item.link} target="_blank" rel="noopener noreferrer" className="flex gap-2 rounded-lg p-1.5 hover:bg-surface-2">
          {body}
        </a>
      ) : (
        <div className="flex gap-2 p-1.5">{body}</div>
      )}
    </li>
  )
}

/**
 * Today in music: your library's first (albums that came out on this day, your artists'
 * birthdays and the like), then music's (the charts' number ones 10, 20, 30... years ago,
 * what happened, films), with where it's from at the bottom. Scrolls in its card.
 */
export function TodayInMusic({ serverId }: { serverId: number }) {
  const found = useToday(serverId)
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { library, number_ones, events, films, pending } = found.data
  const nothing = !library.length && !number_ones.length && !events.length && !films.length
  if (nothing && pending)
    return (
      <p className="flex items-center gap-2 text-sm text-muted">
        <Spinner small /> Looking up today in music history…
      </p>
    )
  if (nothing) return <p className="text-sm text-muted">Nothing found for today.</p>
  return (
    <div className="h-full overflow-y-auto overscroll-y-contain">
      {library.length > 0 && (
        <section aria-label="In your library">
          <Heading>In your library</Heading>
          <ul>
            {library.map((x) => (
              <Mine key={`${x.kind}-${x.rating_key}`} serverId={serverId} item={x} />
            ))}
          </ul>
        </section>
      )}
      {number_ones.length > 0 && (
        <section aria-label="Number ones">
          <Heading>Number ones</Heading>
          <ul>
            {number_ones.map((x, i) => (
              <World key={`${x.chart}-${x.year}`} item={x} again={number_ones[i - 1]?.year === x.year}>
                <span className="block truncate font-medium">{x.text}</span>
                <span className="block truncate text-xs text-muted">
                  {x.artist} · {SHORT[x.chart ?? ''] ?? x.chart}
                </span>
              </World>
            ))}
          </ul>
        </section>
      )}
      {events.length > 0 && (
        <section aria-label="On this day">
          <Heading>On this day</Heading>
          <ul>
            {events.map((x) => (
              <World key={`${x.year}-${x.text}`} item={x}>
                <span className="line-clamp-3">{x.text}</span>
              </World>
            ))}
          </ul>
        </section>
      )}
      {films.length > 0 && (
        <section aria-label="Films">
          <Heading>Films out on this day</Heading>
          <ul>
            {films.map((x) => (
              <World key={`${x.year}-${x.text}`} item={x}>
                <span className="block truncate font-medium">{x.text}</span>
              </World>
            ))}
          </ul>
        </section>
      )}
      {pending && <p className="mt-2 px-1.5 text-xs text-muted">More on its way…</p>}
      <p className="mt-3 px-1.5 text-xs text-muted">
        From{' '}
        <a href="https://en.wikipedia.org/" target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
          Wikipedia
        </a>{' '}
        (
        <a
          href="https://creativecommons.org/licenses/by-sa/4.0/"
          target="_blank"
          rel="noopener noreferrer"
          className="underline hover:text-text"
        >
          CC BY-SA
        </a>
        ),{' '}
        <a href="https://www.wikidata.org/" target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
          Wikidata
        </a>{' '}
        and{' '}
        <a href="https://musicbrainz.org/" target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
          MusicBrainz
        </a>
        .
      </p>
    </div>
  )
}

/** The widget's settings: which charts' number ones it shows (each person's own). */
export function TodayCharts() {
  const me = useMe()
  const save = useSetPreferences()
  const on: Chart[] = me.data?.preferences?.today_charts ?? CHARTS.map((c) => c.id)
  return (
    <div>
      <p className="mb-2 text-sm font-semibold">Number ones from</p>
      <ul className="space-y-2">
        {CHARTS.map((c) => (
          <li key={c.id} className="flex items-center justify-between gap-3 text-sm">
            <span id={`today-chart-${c.id}`}>{c.name}</span>
            <Switch
              labelledBy={`today-chart-${c.id}`}
              on={on.includes(c.id)}
              onChange={(v) => save.mutate({ today_charts: CHARTS.map((x) => x.id).filter((id) => (id === c.id ? v : on.includes(id))) })}
            />
          </li>
        ))}
      </ul>
    </div>
  )
}
