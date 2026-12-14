import { useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useMe, useSetPreferences } from '../api/hooks'
import {
  useAddNewsFeed,
  useMyNews,
  useNews,
  useNewsAdmin,
  useNewsSources,
  useRemoveNewsFeed,
  useSwitchNews,
  useSwitchSuggested,
} from '../api/news'
import { formatRelative } from '../format'
import { Removable } from './Removable'
import { Switch } from './Switch'
import { Tooltip } from './Tooltip'
import { Button, Card, Help, Notice, Spinner } from './ui'
import { fieldFrame } from './looks'

type Feed = Schemas['NewsFeedOut']

/**
 * Music news: the latest stories from the feeds (the server's, an admin's choice, and your
 * own), the ones about artists in your library first and marked; a click opens the story on
 * its site. `artists`: only those. A story about your artists has a cross: no more news about
 * them (kept on your account, undone in the widget's cog).
 */
export function NewsList({ libraryId, artists = false }: { libraryId: number; artists?: boolean }) {
  const found = useNews(libraryId, artists ? 'artists' : 'all')
  const me = useMe()
  const save = useSetPreferences()
  const qc = useQueryClient()
  /** No more news about a story's artists (undone in the widget's cog). */
  const noMore = (names: string[]) => {
    const now = me.data?.preferences?.news_no_artists ?? []
    const have = new Set(now.map((n) => n.toLowerCase()))
    save.mutate(
      { news_no_artists: [...now, ...names.filter((n) => !have.has(n.toLowerCase()))].slice(-500) },
      { onSuccess: () => qc.invalidateQueries({ queryKey: ['news'] }) },
    )
  }
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  if (!found.data.enabled)
    return <p className="text-sm text-muted">Music news is turned off. An admin can turn it on in Settings → Services → Other.</p>
  const stories = found.data.stories
  if (!stories.length)
    return (
      <p className="text-sm text-muted">
        {artists ? 'No recent news about your artists.' : 'No stories yet. They appear within an hour of turning on music news.'}
      </p>
    )
  return (
    <div className="h-full overflow-y-auto overscroll-y-contain">
      <ul className="space-y-1" aria-label={artists ? 'News feed' : 'Music news'}>
        {stories.map((s) => (
          <li key={s.id} className="group relative">
            <a
              href={s.link}
              target="_blank"
              rel="noopener noreferrer"
              className={`flex gap-3 rounded-lg p-1.5 hover:bg-surface-2 ${s.artists.length ? 'pr-9' : ''}`}
            >
              {s.picture ? (
                <img
                  src={`/api/news/stories/${s.id}/picture`}
                  alt=""
                  loading="lazy"
                  className="size-14 shrink-0 rounded-md bg-surface-2 object-cover"
                />
              ) : (
                <span aria-hidden className="flex size-14 shrink-0 items-center justify-center rounded-md bg-surface-2 text-muted">
                  <svg
                    viewBox="0 0 24 24"
                    className="size-5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={1.8}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M4 5h13v14H6a2 2 0 0 1-2-2V5zM17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5" />
                  </svg>
                </span>
              )}
              <span className="min-w-0 flex-1">
                <span className="line-clamp-2 text-sm font-medium group-hover:underline">{s.title}</span>
                <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                  <span>
                    {s.site} · {formatRelative(s.published_at)}
                  </span>
                  {s.artists.map((a) => (
                    <span key={a.item_key} className="rounded-full bg-accent/15 px-2 py-px font-medium text-accent">
                      {a.name}
                    </span>
                  ))}
                </span>
              </span>
            </a>
            {s.artists.length > 0 && (
              <span className="absolute right-1 top-1 opacity-0 transition-opacity focus-within:opacity-100 group-hover:opacity-100 pointer-coarse:opacity-100">
                <Tooltip content={`No more news about ${listed(s.artists.map((a) => a.name))}`}>
                  <button
                    type="button"
                    aria-label={`No more news about ${listed(s.artists.map((a) => a.name))}`}
                    disabled={save.isPending}
                    onClick={() => noMore(s.artists.map((a) => a.name))}
                    className="grid size-7 place-items-center rounded-md text-muted hover:bg-border hover:text-text"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      className="size-4"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={2}
                      strokeLinecap="round"
                      aria-hidden
                    >
                      <path d="M6 6l12 12M18 6 6 18" />
                    </svg>
                  </button>
                </Tooltip>
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

/** "Blur", "Blur and Pulp", "Blur, Pulp and Suede". */
function listed(names: string[]) {
  return names.length < 2 ? (names[0] ?? '') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`
}

/** A news widget's cog: the sources your news comes from, each on or off, and the
 * artists you want no news about (for both news widgets; kept on your account). */
export function NewsSources() {
  const found = useNewsSources()
  const me = useMe()
  const save = useSetPreferences()
  const qc = useQueryClient()
  if (found.isPending) return <Spinner small />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const sources = found.data
  const known = new Set(sources.map((f) => f.id))
  // (from the account, which changes as soon as a switch is turned)
  const out = (me.data?.preferences?.news_left_out ?? sources.filter((f) => f.left_out).map((f) => f.id)).filter((id) => known.has(id))
  const unwanted = me.data?.preferences?.news_no_artists ?? []
  const turn = (id: number, on: boolean) =>
    save.mutate(
      { news_left_out: on ? out.filter((x) => x !== id) : [...out, id] },
      { onSuccess: () => qc.invalidateQueries({ queryKey: ['news'] }) },
    )
  return (
    <div>
      <p className="mb-2 text-sm font-semibold">News from</p>
      {sources.length === 0 ? (
        <p className="text-sm text-muted">No news sources yet. An admin can choose them in Settings → Services → Other.</p>
      ) : (
        <ul className="max-h-72 space-y-2 overflow-y-auto" aria-label="News sources">
          {sources.map((f) => (
            <li key={f.id} className="flex items-center justify-between gap-3 text-sm">
              <span id={`news-source-${f.id}`} className="min-w-0 truncate">
                {f.name}
                {f.yours && <span className="text-muted"> · yours</span>}
              </span>
              <Switch labelledBy={`news-source-${f.id}`} on={!out.includes(f.id)} onChange={(on) => turn(f.id, on)} />
            </li>
          ))}
        </ul>
      )}
      {unwanted.length > 0 && (
        <>
          <p className="mb-2 mt-4 text-sm font-semibold">No news about</p>
          <ul className="flex max-h-40 flex-wrap gap-1.5 overflow-y-auto" aria-label="Artists you want no news about">
            {unwanted.map((name) => (
              <Removable
                key={name}
                label={`News about ${name} again`}
                onRemove={() =>
                  save.mutate(
                    { news_no_artists: unwanted.filter((n) => n !== name) },
                    { onSuccess: () => qc.invalidateQueries({ queryKey: ['news'] }) },
                  )
                }
              >
                {name}
              </Removable>
            ))}
          </ul>
        </>
      )}
      <p className="mt-3 text-xs text-muted">
        Applies to both news widgets. Your own feeds:{' '}
        <Link to="/settings/you/account/news" className="underline">
          Settings
        </Link>
        .
      </p>
    </div>
  )
}

function FeedLine({ feed, children }: { feed: Feed; children: React.ReactNode }) {
  const said = feed.error
    ? `Couldn't be loaded: ${feed.error}`
    : feed.fetched_at
      ? `${feed.stories} ${feed.stories === 1 ? 'story' : 'stories'} · checked ${formatRelative(feed.fetched_at)}`
      : feed.enabled
        ? 'Checked within the hour'
        : null
  return (
    <li className="flex items-center gap-3 py-2 text-sm">
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{feed.title ?? feed.url}</span>
        <span className={`block truncate text-xs ${feed.error ? 'text-danger' : 'text-muted'}`}>{said ?? feed.url}</span>
      </span>
      {children}
    </li>
  )
}

function AddFeed({ everyone = false }: { everyone?: boolean }) {
  const [url, setUrl] = useState('')
  const add = useAddNewsFeed()
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (url.trim()) add.mutate({ url: url.trim(), everyone }, { onSuccess: () => setUrl('') })
  }
  return (
    <form onSubmit={submit} className="space-y-2">
      <div className="flex gap-2">
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://… (an RSS or Atom feed)"
          aria-label="A news feed's address"
          className={`min-w-0 flex-1 ${fieldFrame} px-3 py-1.5 text-sm`}
        />
        <Button type="submit" busy={add.isPending} disabled={!url.trim()}>
          Add
        </Button>
      </div>
      {add.isError && <Notice tone="error">{errorMessage(add.error)}</Notice>}
    </form>
  )
}

/** Settings → Services → Other (admins): news on or off, and everyone's feeds. */
export function NewsAdminCard() {
  const found = useNewsAdmin()
  const turn = useSwitchNews()
  const suggest = useSwitchSuggested()
  const remove = useRemoveNewsFeed()
  // (The same fold throughout: a card that starts open while loading stays open.)
  if (found.isPending)
    return (
      <Card title="Music news" collapsible="news-admin" shown={<Spinner small />}>
        {null}
      </Card>
    )
  if (found.isError)
    return (
      <Card title="Music news" collapsible="news-admin" shown={<Notice tone="error">{errorMessage(found.error)}</Notice>}>
        {null}
      </Card>
    )
  const { enabled, feeds } = found.data
  return (
    // (Folded at first: the switch shows, the feeds once opened.)
    <Card
      title="Music news"
      collapsible="news-admin"
      shown={
        <div className="flex items-start justify-between gap-4 text-sm">
          <span>
            <span id="news-on" className="block font-medium">
              <Help text="The feeds below are checked every hour and their stories kept for two weeks, for Play’s news widgets. Pictures are loaded through Humpback, so readers' addresses stay private. People can add their own feeds too.">
                Music news
              </Help>
            </span>
          </span>
          <Switch on={enabled} onChange={(on) => turn.mutate(on)} labelledBy="news-on" disabled={turn.isPending} />
        </div>
      }
    >
      <div className={`text-sm ${enabled ? '' : 'pointer-events-none opacity-50'}`}>
        <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">Everyone&rsquo;s feeds</p>
        <ul className="divide-y divide-border" aria-label="Everyone's feeds">
          {feeds.map((f) => (
            <FeedLine key={f.suggested ?? f.id} feed={f}>
              {f.suggested ? (
                <Switch
                  on={f.enabled}
                  onChange={(on) => suggest.mutate({ key: f.suggested!, enabled: on })}
                  label={`${f.title}: on or off`}
                />
              ) : (
                <Tooltip content="Remove this feed">
                  <button
                    type="button"
                    aria-label={`Remove ${f.title ?? f.url}`}
                    onClick={() => remove.mutate(f.id!)}
                    className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-danger"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      className="size-4"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={2}
                      strokeLinecap="round"
                      aria-hidden
                    >
                      <path d="M6 6l12 12M18 6 6 18" />
                    </svg>
                  </button>
                </Tooltip>
              )}
            </FeedLine>
          ))}
        </ul>
        <p className="mb-1 mt-3 text-xs text-muted">Add a feed for everyone:</p>
        <AddFeed everyone />
      </div>
    </Card>
  )
}

/** Your own news feeds (shown only to you), once news is on. */
export function YourNewsFeedsCard() {
  const found = useMyNews()
  const remove = useRemoveNewsFeed()
  if (!found.data?.enabled) return null
  const feeds = found.data.feeds
  return (
    <Card title="Personal news feeds">
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Your own feeds for Play&rsquo;s news widgets, alongside the server&rsquo;s (
          <Link to="/play" className="underline">
            Play
          </Link>
          ). Only you can see them and their stories.
        </p>
        {feeds.length > 0 && (
          <ul className="divide-y divide-border" aria-label="Your news feeds">
            {feeds.map((f) => (
              <FeedLine key={f.id} feed={f}>
                <Tooltip content="Remove this feed">
                  <button
                    type="button"
                    aria-label={`Remove ${f.title ?? f.url}`}
                    onClick={() => remove.mutate(f.id!)}
                    className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-danger"
                  >
                    <svg
                      viewBox="0 0 24 24"
                      className="size-4"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={2}
                      strokeLinecap="round"
                      aria-hidden
                    >
                      <path d="M6 6l12 12M18 6 6 18" />
                    </svg>
                  </button>
                </Tooltip>
              </FeedLine>
            ))}
          </ul>
        )}
        <AddFeed />
      </div>
    </Card>
  )
}
