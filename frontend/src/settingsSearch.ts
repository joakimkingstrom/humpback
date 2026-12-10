/** Settings' pages, as the search looks through them, and the sidebars' links to them. */
import { EXPORT_PARTS, SERVICE_KINDS } from './settingsSections'

/** A settings page. `keywords`: what's on it, for the search (the titles of its cards, and
 * the words people would look for). */
export type Section = { to: string; label: string; end?: boolean; keywords?: string; children?: Section[] }

/** Settings → Music files, a page each ('' is the main one). */
export const FILES_PARTS = [
  {
    slug: '',
    title: 'Folder and tools',
    keywords:
      "song songs track tracks music folder path mount artist.jpg Plex's metadata into the files cover tracks into the files artwork in the files embed covers shrink",
  },
  { slug: 'scan', title: 'Folder scan', keywords: 'scan tags lyrics nfo video covers allow changing files tag editing rename' },
  { slug: 'unknown', title: 'Unknown files', keywords: 'identify AcoustID fingerprint folders untagged' },
  { slug: 'history', title: 'Tag history', keywords: 'undo edits changes written' },
] as const

/** Search words for Settings → Services, page by page. */
const SERVICE_KEYWORDS: Record<string, string> = {
  gigs: 'JamBase Ticketmaster Data Thistle setlist.fm concerts events tickets API key',
  playlists: 'Spotify Tidal import app client Unsplash photos',
  artwork: 'fanart.tv logos album cover sources Deezer iTunes Cover Art Archive Tidal image search SearXNG',
  lidarr: 'Lidarr download monitor',
  covers: 'SecondHandSongs originals versions requests',
  files: 'AcoustID fingerprint Chromaprint fpcalc identify',
  musicbrainz: 'contact email User-Agent',
}

/** Search words for Settings → Export & import, page by page. */
const EXPORT_KEYWORDS: Record<string, string> = {
  history: 'Last.fm ListenBrainz plays scrobbles JSONL download',
  library: 'ratings plays CSV JSON download',
  gigs: 'setlist.fm spreadsheet CSV calendar ICS',
  logos: 'logo packs share',
}
export type Group = { name: string; sections: Section[] }

/** The Settings sections, in groups: yours, your server's library (owners), and the admin's. */
export function settingsGroups(owner: boolean, admin: boolean): Group[] {
  const groups: Group[] = [
    {
      name: 'You',
      sections: [
        {
          to: '/settings/scrobbling',
          label: 'Scrobbling',
          keywords: 'Last.fm ListenBrainz Maloja Koito Multi-Scrobbler Libre.fm scrobble send plays',
        },
        {
          to: '/settings/listening',
          label: 'Listening history',
          keywords: 'plays from Plex skips history delete',
        },
        { to: '/settings/game', label: 'Guess the intro', keywords: 'game rounds guesses seconds playlist popularity' },
        {
          to: '/settings/export',
          label: 'Export & import',
          keywords: 'download backup',
          children: EXPORT_PARTS.filter((p) => !p.owners || owner).map((p) => ({
            to: `/settings/export/${p.slug}`,
            label: p.title,
            keywords: `${p.about} ${EXPORT_KEYWORDS[p.slug] ?? ''}`,
          })),
        },
        { to: '/settings/jobs', label: 'Jobs', keywords: 'running waiting finished queue stop worker' },
      ],
    },
  ]
  if (owner)
    groups.push({
      name: 'Library',
      sections: [
        {
          to: '/settings/files',
          label: 'Music files',
          children: FILES_PARTS.map((p) => ({
            to: p.slug ? `/settings/files/${p.slug}` : '/settings/files',
            label: p.title,
            end: !p.slug,
            keywords: p.keywords,
          })),
        },
        { to: '/settings/new-music', label: 'New music', keywords: 'new releases albums added automatic actions playlist' },
        {
          to: '/settings/playlist-images',
          label: 'Playlist images',
          keywords: 'playlist cover image artwork preset font colours gradient pattern artist photo fanart.tv gigs',
        },
      ],
    })
  if (admin)
    groups.push({
      name: 'Admin',
      sections: [
        {
          to: '/settings/users',
          label: 'Users & access',
          keywords: 'who can sign in allowlist approved servers open admins users achievements music requests add limits quota Lidarr',
        },
        {
          to: '/settings/library',
          label: 'Library tuning',
          keywords: 'song songs track tracks popularity Last.fm listeners top tracks sync schedule',
        },
        { to: '/settings/tailscale', label: 'Tailscale', keywords: 'tailnet remote access HTTPS certificate Serve Funnel internet ts.net' },
        {
          to: '/settings/other-servers',
          label: 'Other servers',
          keywords:
            'pair pairing invite link federation friends another Humpback server key revoke signed requests limit share library shared sharing',
        },
        {
          to: '/settings/metadata',
          label: 'Metadata',
          keywords:
            'MusicBrainz genres release dates labels release types countries band members titles tags fill blanks suggest replace never review suggestions paired servers friends take metadata spot checks',
        },
        ...(owner
          ? [
              {
                to: '/settings/sonic',
                label: 'Sonic analysis',
                keywords:
                  'humpback-sonic analyser level jobs sounds like Plex compare which sounds more like it follows better heavier dial instruments test',
              },
            ]
          : []),
        {
          to: '/settings/fonts',
          label: 'Text logo fonts',
          keywords: 'fonts artist logos',
          children: [
            { to: '/settings/fonts/offered', label: 'Offered', keywords: 'fonts list remove' },
            { to: '/settings/fonts/add', label: 'Add from Google Fonts', keywords: 'fonts Google' },
          ],
        },
        {
          to: '/settings/services',
          label: 'Services',
          keywords: 'API keys status',
          children: SERVICE_KINDS.map((k) => ({
            to: `/settings/services/${k.slug}`,
            label: k.title,
            keywords: `${k.about} ${SERVICE_KEYWORDS[k.slug] ?? ''}`,
          })),
        },
      ],
    })
  return groups
}

/** Settings → Player's pages, for the search. */
export const PLAYER_SEARCH: Section[] = [
  {
    to: '/settings/player/playing/taps',
    label: 'Tapping and holding',
    keywords: 'play 1-tap 2-tap tap quick menu click hold long press swap',
  },
  {
    to: '/settings/player/playing/autoplay',
    label: 'Autoplay and history',
    keywords: 'autoplay next album recently played history scrobble private record staging',
  },
  {
    to: '/settings/player/playing/sound',
    label: 'Sound',
    keywords: 'quality mobile data AAC hi-res FLAC loudness levelling ReplayGain preamp limiter headroom DSD downmix stereo equaliser EQ',
  },
  {
    to: '/settings/player/fades',
    label: 'Fades and skipping',
    keywords: 'sweet fades crossfade fade length skip next long press hold',
  },
  {
    to: '/settings/player/radios',
    label: 'Radios and MOAR!',
    keywords: 'radio degrees roam bridge dj stretch tracks between close enough moar deep cuts favourites',
  },
  {
    to: '/settings/player/layout',
    label: 'Layout',
    keywords: 'song songs track tracks sidebar mini player size cover side track list flip',
  },
  { to: '/settings/player/casting', label: 'Casting', keywords: 'cast chromecast airplay tv receiver' },
  { to: '/settings/player/links', label: 'Public links', keywords: 'share sharing public links bandwidth expiry mix tape cd' },
  { to: '/settings/player/shortcuts', label: 'Keyboard shortcuts', keywords: 'keyboard keys shortcuts hotkeys space' },
]

/** Settings → Common's pages (the first is at /settings itself). */
export const COMMON_PAGES = [
  {
    slug: 'look',
    label: 'Theme and appearance',
    keywords:
      "theme light dark system style soft pop your own colours from what's playing background album covers blur accent colour fonts typeface headings text phone open on rate home screen install",
  },
  {
    slug: 'music',
    label: 'Your music',
    keywords: 'music folder read again covers kept at Plex server connect reconnect disconnect bring over import music library sync',
  },
  { slug: 'news', label: 'Your news feeds', keywords: 'news feeds RSS widgets' },
] as const
export type CommonPage = (typeof COMMON_PAGES)[number]['slug']
export const commonTo = (slug: CommonPage) => (slug === 'look' ? '/settings' : `/settings/common/${slug}`)

/** Common's pages as the sidebar and the search have them. `news`: whether news is on (its
 * page is only there then). */
export function commonSections(news: boolean): Section[] {
  return COMMON_PAGES.filter((p) => p.slug !== 'news' || news).map((p) => ({
    to: commonTo(p.slug),
    label: p.label,
    end: true,
    keywords: p.keywords,
  }))
}

/** Neither Explore's, Player's nor Common's: About and the profile page. */
const OTHERS: Section[] = [
  { to: '/settings/about', label: 'About', keywords: 'version release notes update check newer' },
  {
    to: '/profile',
    label: 'Your profile',
    keywords: 'song songs track tracks notifications lyrics icons track previews play button achievements phone start page',
  },
]

/** Another tab's pages, named with it ("Player: sound"). */
const of = (tab: string, sections: Section[]): Section[] =>
  sections.map((s) => ({ ...s, label: `${tab}: ${s.label[0].toLowerCase()}${s.label.slice(1)}` }))

/** Only in Explore's search results: Common's and Player's pages and the rest, so "theme" finds
 * it from there. */
export const ELSEWHERE: Group = {
  name: 'Elsewhere',
  sections: [...of('Common', commonSections(false)), ...of('Player', PLAYER_SEARCH), ...OTHERS],
}

/** What Player's search looks through: its own pages first, then Explore's and the rest. */
export function playerSearchGroups(owner: boolean, admin: boolean): Group[] {
  return [
    { name: 'Player', sections: PLAYER_SEARCH },
    ...settingsGroups(owner, admin),
    { name: 'Elsewhere', sections: [...of('Common', commonSections(false)), ...OTHERS] },
  ]
}

/** What Common's search looks through: its own pages first, then Explore's and the rest. */
export function commonSearchGroups(owner: boolean, admin: boolean, news: boolean): Group[] {
  return [
    { name: 'Common', sections: commonSections(news) },
    ...settingsGroups(owner, admin),
    { name: 'Elsewhere', sections: [...of('Player', PLAYER_SEARCH), ...OTHERS] },
  ]
}

/** Lower case, without accents ("Sigur Rós" finds "ros"). */
function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()
}

/** The groups narrowed to what matches every word of `query`, like the macOS settings: a page
 * matches by its name or its keywords; a page with parts keeps the parts that match (all of
 * them when the page's own name matches). */
export function searchGroups(groups: Group[], query: string): Group[] {
  const words = fold(query).split(/\s+/).filter(Boolean)
  if (!words.length) return groups
  const hit = (...texts: (string | undefined)[]) => {
    const haystack = fold(texts.filter(Boolean).join(' '))
    return words.every((w) => haystack.includes(w))
  }
  return groups
    .map((g) => ({
      ...g,
      sections: g.sections.flatMap((s): Section[] => {
        if (!s.children) return hit(s.label, s.keywords) ? [s] : []
        if (hit(s.label, s.keywords)) return [s]
        const children = s.children.filter((c) => hit(s.label, c.label, c.keywords))
        return children.length ? [{ ...s, children }] : []
      }),
    }))
    .filter((g) => g.sections.length > 0)
}

/** A settings sidebar's link, and a page's part under it. */
export const settingsLink = ({ isActive }: { isActive: boolean }) =>
  `block rounded-lg px-3 py-1.5 text-sm ${isActive ? 'pop-on bg-surface-2 font-medium text-text' : 'text-muted hover:text-text'}`
export const settingsSubLink = ({ isActive }: { isActive: boolean }) =>
  `block rounded-md px-2 py-1 text-sm ${isActive ? 'font-medium text-accent' : 'text-muted hover:text-text'}`
