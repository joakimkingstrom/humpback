import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { imageUrl } from '../api/library'
import { useMe, useSetPreferences } from '../api/hooks'
import { useToday } from '../api/today'
import { Switch } from './Switch'
import { Notice, Spinner } from './ui'
import { useSideways, useWide } from './widgetRoom'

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
 * anniversaries in the accent). In a year's column (`column`), the column says the year and how
 * long ago. */
function Mine({ libraryId, item, column = false }: { libraryId: number; item: LibraryItem; column?: boolean }) {
  const album = item.kind === 'album'
  const round = item.years % 10 === 0
  return (
    <li>
      <Link
        to={album ? `/library/albums/${item.item_key}` : `/library/artists/${item.item_key}`}
        className="flex items-center gap-3 rounded-lg p-1.5 hover:bg-surface-2"
      >
        <img
          src={imageUrl(libraryId, item.thumb, 96) ?? undefined}
          alt=""
          loading="lazy"
          className={`size-10 shrink-0 bg-surface-2 object-cover ${album ? 'rounded' : 'rounded-full'}`}
        />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{item.title}</span>
          <span className="block truncate text-xs text-muted">
            {column
              ? album
                ? item.artist
                : SAID[item.kind]
              : [album ? item.artist : null, `${SAID[item.kind]} ${item.year}`].filter(Boolean).join(' · ')}
          </span>
        </span>
        {!column && (
          <span
            className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium tabular-nums ${round ? 'bg-accent/15 text-accent' : 'bg-surface-2 text-muted'}`}
          >
            {item.years} {item.years === 1 ? 'year' : 'years'}
          </span>
        )}
      </Link>
    </li>
  )
}

/** One of music's: its year, then what (a link to its Wikipedia page, when there's one); in a
 * year's `column`, without the year. */
function World({ item, again, column = false, children }: { item: WorldItem; again?: boolean; column?: boolean; children: ReactNode }) {
  const body = (
    <>
      {!column && <Year year={item.year} again={again} />}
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

/** A number one: its year, the track (its album in your library when it's there, else its
 * Wikipedia page), its artist (theirs in your library when they're there) and the chart. */
function NumberOne({ item, again = false, column = false }: { item: WorldItem; again?: boolean; column?: boolean }) {
  const link = 'rounded hover:underline'
  const title = item.album_key ? (
    <Link to={`/library/albums/${item.album_key}`} className={`${link} text-accent`}>
      {item.text}
    </Link>
  ) : item.link ? (
    <a href={item.link} target="_blank" rel="noopener noreferrer" className={link}>
      {item.text}
    </a>
  ) : (
    item.text
  )
  return (
    <li className="flex gap-2 rounded-lg p-1.5">
      {!column && <Year year={item.year} again={again} />}
      <span className="min-w-0 flex-1 text-sm">
        <span className="block truncate font-medium">{title}</span>
        <span className="block truncate text-xs text-muted">
          {item.artist_key ? (
            <Link to={`/library/artists/${item.artist_key}`} className="rounded text-text hover:underline">
              {item.artist}
            </Link>
          ) : (
            item.artist
          )}{' '}
          · {SHORT[item.chart ?? ''] ?? item.chart}
        </span>
      </span>
    </li>
  )
}

const SOURCES = {
  wikipedia: (
    <>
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
      )
    </>
  ),
  wikidata: (
    <a href="https://www.wikidata.org/" target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
      Wikidata
    </a>
  ),
  musicbrainz: (
    <a href="https://musicbrainz.org/" target="_blank" rel="noopener noreferrer" className="underline hover:text-text">
      MusicBrainz
    </a>
  ),
}

/** Where it's from, pinned to the bottom of the card (under the list, which scrolls). */
function From({ sources }: { sources: (keyof typeof SOURCES)[] }) {
  return (
    <p className="mt-3 shrink-0 px-1.5 text-xs text-muted">
      From{' '}
      {sources.map((s, i) => (
        <span key={s}>
          {i > 0 && (i < sources.length - 1 ? ', ' : i > 1 ? ', and ' : ' and ')}
          {SOURCES[s]}
        </span>
      ))}
      .
    </p>
  )
}

/** A Today in music widget: today's, once it's in (`nothing`: what it says when there's
 * none); its list scrolls in its card, and where it's `from` stays at the card's bottom. */
function Today({
  libraryId,
  has,
  nothing,
  from,
  children,
}: {
  libraryId: number
  has: (t: Schemas['TodayOut']) => boolean
  nothing: string
  from?: (keyof typeof SOURCES)[]
  children: (t: Schemas['TodayOut']) => ReactNode
}) {
  const found = useToday(libraryId)
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const today = found.data
  if (!has(today))
    return today.pending ? (
      <p className="flex items-center gap-2 text-sm text-muted">
        <Spinner small /> Looking up today in music history…
      </p>
    ) : (
      <p className="text-sm text-muted">{nothing}</p>
    )
  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-y-contain">
        {children(today)}
        {today.pending && <p className="mt-2 px-1.5 text-xs text-muted">Loading more…</p>}
      </div>
      {from && <From sources={from} />}
    </div>
  )
}

/** What's in a list, by year, in the order it came (newest first). */
function byYear<T extends { year: number }>(items: T[]): { year: number; items: T[] }[] {
  const years: { year: number; items: T[] }[] = []
  for (const x of items) {
    const last = years.at(-1)
    if (last?.year === x.year) last.items.push(x)
    else years.push({ year: x.year, items: [x] })
  }
  return years
}

/** Gap between the years' columns (px). */
const YEAR_GAP = 24

/** A wide widget's list: the years side by side, newest first, each a column of what's from it
 * under the year and how long ago (`round`: round anniversaries in the accent, as your library's
 * are). The columns share the widget's width, each at least 240px; more than fit scroll sideways
 * (the arrows at the ends, a trackpad or a swipe). */
function Years<T extends { year: number }>({
  items,
  label,
  round = false,
  item,
}: {
  items: T[]
  label: string
  round?: boolean
  item: (x: T) => ReactNode
}) {
  // (The arrows halfway down, as the other widgets have them.)
  const { list, ends, look, arrow } = useSideways(YEAR_GAP, '50%')
  // (This year, read once: for how long ago each year was.)
  const [now] = useState(() => new Date().getFullYear())
  return (
    <div className="group/strip relative h-full">
      <ol
        ref={list}
        onScroll={look}
        aria-label={label}
        className="no-scrollbar flex h-full snap-x snap-mandatory overflow-x-auto overscroll-x-contain"
        style={{ gap: YEAR_GAP }}
      >
        {byYear(items).map(({ year, items: those }) => {
          const ago = now - year
          return (
            <li key={year} aria-label={String(year)} className="flex min-w-60 flex-1 basis-0 snap-start flex-col">
              <h3 className="mb-1 flex items-baseline gap-2 px-1.5">
                <span className="text-lg font-semibold tabular-nums">{year}</span>
                <span className={`text-xs ${round && ago % 10 === 0 ? 'font-medium text-accent' : 'text-muted'}`}>
                  {ago} {ago === 1 ? 'year' : 'years'} ago
                </span>
              </h3>
              <ul className="min-h-0 flex-1 overflow-y-auto overscroll-y-contain">{those.map(item)}</ul>
            </li>
          )
        })}
      </ol>
      {ends.left && arrow('left')}
      {ends.right && arrow('right')}
    </div>
  )
}

const released = (t: Schemas['TodayOut']) => t.library.filter((x) => x.kind === 'album')
const people = (t: Schemas['TodayOut']) => t.library.filter((x) => x.kind !== 'album')

/** Released on this day: your library's albums that came out on this day, newest first. */
export function TodayReleases({ libraryId }: { libraryId: number }) {
  const wide = useWide()
  return (
    <Today libraryId={libraryId} has={(t) => released(t).length > 0} nothing="None of your albums came out on this day.">
      {(t) =>
        wide ? (
          <Years
            items={released(t)}
            label="Released on this day"
            round
            item={(x) => <Mine key={x.item_key} libraryId={libraryId} item={x} column />}
          />
        ) : (
          <ul aria-label="Released on this day">
            {released(t).map((x) => (
              <Mine key={x.item_key} libraryId={libraryId} item={x} />
            ))}
          </ul>
        )
      }
    </Today>
  )
}

/** Births and deaths: your artists born, formed, split up or died on this day, newest first. */
export function TodayPeople({ libraryId }: { libraryId: number }) {
  const wide = useWide()
  return (
    <Today
      libraryId={libraryId}
      has={(t) => people(t).length > 0}
      nothing="None of your artists were born, formed, split up, or died on this day."
      from={['wikidata', 'musicbrainz']}
    >
      {(t) =>
        wide ? (
          <Years
            items={people(t)}
            label="Births and deaths"
            round
            item={(x) => <Mine key={`${x.kind}-${x.item_key}`} libraryId={libraryId} item={x} column />}
          />
        ) : (
          <ul aria-label="Births and deaths">
            {people(t).map((x) => (
              <Mine key={`${x.kind}-${x.item_key}`} libraryId={libraryId} item={x} />
            ))}
          </ul>
        )
      }
    </Today>
  )
}

/** Number ones: the charts' number ones 10, 20, 30... years ago, newest first, linked to your
 * library where they're in it. */
export function TodayNumberOnes({ libraryId }: { libraryId: number }) {
  const wide = useWide()
  return (
    <Today
      libraryId={libraryId}
      has={(t) => t.number_ones.length > 0}
      nothing="No number ones found for this day. To choose the charts, edit the page and click the cog."
      from={['wikipedia']}
    >
      {(t) =>
        wide ? (
          <Years items={t.number_ones} label="Number ones" item={(x) => <NumberOne key={`${x.chart}-${x.year}`} item={x} column />} />
        ) : (
          <ul aria-label="Number ones">
            {t.number_ones.map((x, i) => (
              <NumberOne key={`${x.chart}-${x.year}`} item={x} again={t.number_ones[i - 1]?.year === x.year} />
            ))}
          </ul>
        )
      }
    </Today>
  )
}

/** On this day in music: what happened, and films about music out on this day, newest first. */
export function TodayMore({ libraryId }: { libraryId: number }) {
  const wide = useWide()
  return (
    <Today
      libraryId={libraryId}
      has={(t) => t.events.length + t.films.length > 0}
      nothing="Nothing found for this day."
      from={['wikipedia', 'wikidata']}
    >
      {(t) =>
        wide ? (
          // (A year's films under its events, each marked: a stable sort keeps the events first.)
          <Years
            items={[...t.events, ...t.films].sort((a, b) => b.year - a.year)}
            label="On this day in music"
            item={(x) => (
              <World key={`${x.kind}-${x.year}-${x.text}`} item={x} column>
                {x.kind === 'film' ? (
                  <>
                    <span className="block text-[11px] font-semibold uppercase tracking-wide text-muted">Film</span>
                    <span className="block truncate font-medium">{x.text}</span>
                  </>
                ) : (
                  <span className="line-clamp-3">{x.text}</span>
                )}
              </World>
            )}
          />
        ) : (
          <>
            {t.events.length > 0 && (
              <section aria-label="What happened">
                <Heading>What happened</Heading>
                <ul>
                  {t.events.map((x, i) => (
                    <World key={`${x.year}-${x.text}`} item={x} again={t.events[i - 1]?.year === x.year}>
                      <span className="line-clamp-3">{x.text}</span>
                    </World>
                  ))}
                </ul>
              </section>
            )}
            {t.films.length > 0 && (
              <section aria-label="Films about music">
                <Heading>Films about music</Heading>
                <ul>
                  {t.films.map((x) => (
                    <World key={`${x.year}-${x.text}`} item={x}>
                      <span className="block truncate font-medium">{x.text}</span>
                    </World>
                  ))}
                </ul>
              </section>
            )}
          </>
        )
      }
    </Today>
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
