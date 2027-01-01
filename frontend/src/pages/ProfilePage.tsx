import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef } from 'react'
import { Link } from 'react-router'
import { api, errorMessage, unwrap } from '../api/client'
import { useMe, useSetPicture, useSetPreferences } from '../api/hooks'
import { AchievementList } from '../components/Achievements'
import { GigPlaylistsCard } from '../components/GigPlaylistsCard'
import { iconButton } from '../components/looks'
import { SharedWithYouCard } from '../components/SharedWithYouCard'
import { Tooltip } from '../components/Tooltip'
import { Avatar, Badge, Card, Columns, Help, Notice, Spinner } from '../components/ui'
import { formatCount, formatDate } from '../format'
import { Segmented } from '../components/Segmented'
import { MyLibraryCard } from '../myLibrary/ProfileCard'
import { PhoneCard } from './SettingsPage'

function useProfile() {
  return useQuery({ queryKey: ['me', 'profile'], queryFn: () => unwrap(api.GET('/api/auth/me/profile')) })
}

function Toggle({
  label,
  checked,
  onChange,
  children,
}: {
  label: string
  checked: boolean
  onChange: (on: boolean) => void
  children?: string
}) {
  return (
    <label className="flex items-start gap-3 text-sm">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-0.5" />
      <span className="font-medium">{children ? <Help text={children}>{label}</Help> : label}</span>
    </label>
  )
}

const PICTURE_ICONS = {
  change:
    'M4 8h3l1.5-2.5h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1zM12 16.5a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4z',
  remove: 'M4 7h16M10 11v6M14 11v6M6 7l1 12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-12M9 7V4h6v3',
}

function PictureIcon({ d }: { d: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-[18px]"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={d} />
    </svg>
  )
}

/** Your picture, with the buttons that change it and take it away. */
function ProfilePicture({ url, name }: { url?: string | null; name: string }) {
  const set = useSetPicture()
  const input = useRef<HTMLInputElement>(null)
  return (
    <div className="flex shrink-0 flex-col items-center gap-1">
      <span className="[&>*]:size-16 [&>*]:text-2xl">
        <Avatar url={url} name={name} />
      </span>
      <input
        ref={input}
        type="file"
        accept="image/*"
        aria-label="A picture of you"
        className="sr-only"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) set.mutate(file)
          e.target.value = ''
        }}
      />
      <span className="flex">
        <Tooltip content={url ? 'Change your picture' : 'Add a picture of you'}>
          <button
            type="button"
            aria-label={url ? 'Change your picture' : 'Add a picture of you'}
            disabled={set.isPending}
            onClick={() => input.current?.click()}
            className={iconButton}
          >
            <PictureIcon d={PICTURE_ICONS.change} />
          </button>
        </Tooltip>
        {url && (
          <Tooltip content="Remove your picture">
            <button
              type="button"
              aria-label="Remove your picture"
              disabled={set.isPending}
              onClick={() => set.mutate(null)}
              className={iconButton}
            >
              <PictureIcon d={PICTURE_ICONS.remove} />
            </button>
          </Tooltip>
        )}
      </span>
      {set.isError && <p className="max-w-40 text-center text-xs text-danger">{errorMessage(set.error)}</p>}
    </div>
  )
}

/** Settings → You → Profile (and where the avatar leads): who you are here and a few numbers,
 * then what Humpback tells you about and how it opens on a phone. */
export function ProfilePage() {
  const me = useMe()
  const profile = useProfile()
  const save = useSetPreferences()
  if (profile.isPending || me.isPending) return <Spinner />
  if (profile.isError) return <Notice tone="error">{errorMessage(profile.error)}</Notice>
  const p = profile.data
  const prefs = me.data?.preferences
  const numbers: [string, number, string][] = [
    ['Scrobbles', p.scrobbles, '/history/scrobbles'],
    ['Ratings', p.ratings, '/history/ratings'],
    ['Gigs been to', p.gigs, '/gigs/been-to'],
  ]
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-4">
        <ProfilePicture url={p.thumb_url} name={p.username} />
        <div className="min-w-0">
          <h3 aria-level={2} className="truncate font-display text-2xl font-bold tracking-tight">
            {p.username}
          </h3>
          <p className="text-sm text-muted">{[p.email, `Member since ${formatDate(p.joined_at)}`].filter(Boolean).join(' · ')}</p>
        </div>
        {p.is_admin && <Badge tone="accent">Admin</Badge>}
      </div>

      <div>
        <div className="grid grid-cols-3 gap-3">
          {numbers.map(([label, value, to]) => (
            <Link key={label} to={to} className="rounded-xl border border-border bg-surface p-4 hover:border-accent/50">
              <p className="text-[13px] font-semibold text-muted">{label}</p>
              <p className="font-display text-2xl font-bold tabular-nums sm:text-3xl">{formatCount(value)}</p>
            </Link>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted">
          {`Ratings: ${formatCount(p.rated_tracks ?? 0)} ${p.rated_tracks === 1 ? 'track' : 'tracks'}, ${formatCount(p.rated_albums ?? 0)} ${p.rated_albums === 1 ? 'album' : 'albums'} and ${formatCount(p.rated_artists ?? 0)} ${p.rated_artists === 1 ? 'artist' : 'artists'}.`}
        </p>
        {p.first_listen_at && (
          <p className="mt-2 text-xs text-muted">Your listening history goes back to {formatDate(p.first_listen_at)}.</p>
        )}
      </div>

      <Columns
        left={
          <>
            <Card
              help="The bell in the header tells you when one of your connections stops working: a server, a scrobble service, or a calendar link."
              title="Notifications"
            >
              <div className="space-y-3">
                {p.is_admin && (
                  <Toggle
                    label="This server’s services too"
                    checked={prefs?.instance_notifications ?? true}
                    onChange={(instance_notifications) => save.mutate({ instance_notifications })}
                  >
                    Service keys and their limits (JamBase, Ticketmaster, Data Thistle), and image search. Other admins always get these.
                  </Toggle>
                )}
              </div>
            </Card>
            <RatingsCard />
            <PhoneCard />
            <MyLibraryCard />
            <SharedWithYouCard />
            <GigPlaylistsCard />
          </>
        }
        right={
          <Card title="Achievements">
            <Toggle label="Achievements" checked={prefs?.achievements ?? true} onChange={(achievements) => save.mutate({ achievements })}>
              Small, silly rewards for milestones in your library, ratings, gigs, and games, with a pop-up when one unlocks. When off, there
              are no pop-ups and the list is hidden.
            </Toggle>
            {prefs?.achievements !== false && (
              <div className="mt-4 border-t border-border pt-4">
                <AchievementList />
              </div>
            )}
          </Card>
        }
      />
      {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
    </div>
  )
}

/** You → Profile: how the person rates, everywhere (components/RatingScale). */
export function RatingsCard() {
  const ratings = useMe().data?.preferences?.ratings ?? { scale: 'half' as const, like: 6 as const }
  const save = useSetPreferences()
  return (
    <Card
      title="Ratings"
      help="How you rate tracks, albums, and artists, everywhere in Humpback. Ratings are kept as stars whichever you choose, so you can change your mind later."
    >
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span className="font-medium">Rate with</span>
          <Segmented
            label="Rate with"
            value={ratings.scale}
            options={[
              ['half', 'Half stars'],
              ['whole', 'Whole stars'],
              ['thumbs', 'Like and dislike'],
            ]}
            tips={{
              half: 'Five stars, with halves.',
              whole: 'Five stars, whole ones only.',
              thumbs: 'A thumb up or down. A dislike is kept as one star.',
            }}
            onChange={(scale) => save.mutate({ ratings: { ...ratings, scale } })}
          />
        </div>
        {ratings.scale === 'thumbs' && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Help text="What a like is kept as. Radios, playlists, and Rediscover count every like as a favourite either way; it matters if you go back to stars.">
              <span className="font-medium">A like counts as</span>
            </Help>
            <Segmented
              label="A like counts as"
              value={String(ratings.like) as '6' | '8' | '10'}
              options={[
                ['6', '3 stars'],
                ['8', '4 stars'],
                ['10', '5 stars'],
              ]}
              onChange={(like) => save.mutate({ ratings: { ...ratings, like: Number(like) as 6 | 8 | 10 } })}
            />
          </div>
        )}
      </div>
    </Card>
  )
}

/** Play → Layout: a small icon on tracks and albums for the lyrics their files have. */
export function LyricsIconsCard() {
  const prefs = useMe().data?.preferences
  const save = useSetPreferences()
  const qc = useQueryClient()
  return (
    <Card title="Lyrics icons">
      <Toggle
        label="On"
        checked={prefs?.lyrics_icons ?? false}
        onChange={(lyrics_icons) =>
          save.mutate(
            { lyrics_icons },
            // Artist and album pages already open fetch them again, with the lyrics.
            {
              onSuccess: () => void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === 'servers' && q.queryKey[2] === 'library' }),
            },
          )
        }
      >
        A small icon on tracks (plain, synced, word-synced, or no lyrics) and albums (all, some, or none of their tracks), based on the
        music files. Needs the music folder to be scanned (Settings → Library → Folders).
      </Toggle>
    </Card>
  )
}

/** Play → Layout: artists sorted without a leading "The" (and the like, in a few languages). */
export function IgnoreArticlesCard() {
  const prefs = useMe().data?.preferences
  const save = useSetPreferences()
  const qc = useQueryClient()
  return (
    <Card title="Sorting artists">
      <Toggle
        label="Ignore articles like “The”"
        checked={prefs?.ignore_articles ?? false}
        onChange={(ignore_articles) =>
          save.mutate(
            { ignore_articles },
            // Lists already open are fetched again, in the new order.
            { onSuccess: () => void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === 'servers' }) },
          )
        }
      >
        The Beatles under B, Die Antwoord under A. Ignores one article at the start of a name, in English, German, French, Spanish, Italian,
        and Dutch. A sort name in the files (“Beatles, The”) still takes priority. Apps using Subsonic get the same order.
      </Toggle>
    </Card>
  )
}

/** Play → Layout: a preview button on every track in Explore. */
export function TrackPreviewsCard() {
  const prefs = useMe().data?.preferences
  const save = useSetPreferences()
  return (
    <Card title="Track previews">
      <Toggle label="On" checked={prefs?.track_previews ?? false} onChange={(track_previews) => save.mutate({ track_previews })}>
        On album and artist pages in Explore, a round button on each track plays a 40-second preview (from where the music starts), as on
        Rate. In Play, previews are in a track’s quick menu instead (right-click, or its … button).
      </Toggle>
    </Card>
  )
}
