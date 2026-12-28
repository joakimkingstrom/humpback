/** Settings' tabs, pages and parts: what the sidebars list, what the search looks through,
 * and where the addresses from before they were sorted this way lead now. */

/** Who a page is for: everyone; the admins; the owner of the library in use; an admin who
 * owns it; or whoever has a Plex server connected (and the admins). */
export type Who = 'admin' | 'owner' | 'owner-admin' | 'plex' | 'news'
/** What decides which pages someone has. */
export type Seen = { owner: boolean; admin: boolean; plex: boolean; news: boolean }

/** A page's part: a page of its own under it. `about`: what it's for, a tooltip on its name
 * in the sidebar. */
export type Part = { slug: string; label: string; keywords?: string; about?: string; who?: Who }
/** A settings page. `keywords`: what's on it, for the search (the titles of its cards, and
 * the words people would look for). */
export type Page = { slug: string; label: string; keywords?: string; about?: string; who?: Who; parts?: Part[] }
export type TabSlug = 'common' | 'explore' | 'play' | 'about' | 'you'
export type Tab = { slug: TabSlug; label: string; groups: { name: string; pages: Page[] }[] }

export const TABS: Tab[] = [
  {
    slug: 'common',
    label: 'Common',
    groups: [
      {
        name: 'Your music',
        pages: [
          {
            slug: 'library',
            label: 'Library',
            who: 'owner',
            parts: [
              {
                slug: 'folders',
                label: 'Folders',
                keywords:
                  'music folder path mount read again scan artist.jpg pictures album covers kept at max size original artists pictures music library tracks albums allow changing files tag editing rename read only new music albums added automatic actions on import playlist',
              },
              {
                slug: 'merges',
                label: 'Merges',
                who: 'admin',
                keywords: 'merged merge artists albums listed twice duplicates same take back split',
              },
              {
                slug: 'tuning',
                label: 'Tuning',
                who: 'admin',
                keywords: 'popularity Last.fm ListenBrainz listeners top tracks top artists preview ranking',
              },
              {
                slug: 'tools',
                label: 'Tools',
                keywords:
                  'album artwork in the files embed covers shrink logo packs artist logos share Plex import ratings play counts playlists similar artists styles moods pictures connect disconnect',
              },
            ],
          },
          {
            slug: 'sonic',
            label: 'Sonic analysis',
            who: 'owner-admin',
            parts: [
              {
                slug: 'general',
                label: 'General',
                keywords: 'humpback-sonic analyser level jobs analysis analysed tracks',
                about:
                  'Humpback’s own sonic analysis (the sonic service): how much of the library has been analysed, and what the analyser is set to do. The dials and instruments it learns from your answers are on the neighbouring pages.',
              },
              { slug: 'dials', label: 'Custom dials', keywords: 'dials of your own how much they agree Plex compare' },
              {
                slug: 'training',
                label: 'Dial presets',
                keywords: 'which sounds more like it follows better which is heavier more energetic dial survey',
              },
              { slug: 'instruments', label: 'Instruments', keywords: 'instruments is it there which instruments does it hear test' },
            ],
          },
        ],
      },
      {
        name: 'Admin',
        pages: [
          {
            slug: 'users',
            label: 'Users & access',
            who: 'admin',
            parts: [
              {
                slug: 'general',
                label: 'General',
                keywords: 'admins users invites invite user link achievements music requests add limits quota Lidarr servers approved Plex',
              },
              {
                slug: 'oidc',
                label: 'OIDC',
                about:
                  'Signing in with an OpenID Connect provider (Authentik, Keycloak, Pocket ID and the like), and Cloudflare Access in front of Humpback.',
                keywords:
                  'OIDC OpenID Connect sign-in provider single sign-on SSO Authentik Keycloak Pocket ID issuer client ID secret redirect Cloudflare Access team domain audience tag AUD',
              },
            ],
          },
          {
            slug: 'network',
            label: 'humpback.network',
            who: 'admin',
            parts: [
              {
                slug: 'general',
                label: 'General',
                keywords:
                  'other servers open network take part figures counted be counted map gaps library shape paired this humpback name address key change the key federation signed requests budget buoy reached through the buoy buoy address relay echo container',
              },
              {
                slug: 'metadata',
                label: 'Metadata',
                about:
                  'Humpback looks up the releases and artists in your library on MusicBrainz, and can request them from paired servers in bulk first, speeding things up. You choose what may change, field by field.',
                keywords:
                  'MusicBrainz genres release dates labels release types countries band members titles tags fill blanks suggest replace never review suggestions paired servers friends take metadata spot checks ingest sharing',
              },
              {
                slug: 'sharing',
                label: 'Sharing',
                about:
                  'Servers whose admins know each other. One admin creates a pairing link, and the other admin uses it. Pairing shares no music by itself. Paired servers can share sound analysis, similar artists, styles, and moods, biographies, reviews, and ratings, taught dials, gigs, artist pictures, and library figures and shape.',
                keywords:
                  'pair pairing paired humpbacks invite link friends another Humpback server revoke end pairing limit share library shared sharing people sound analysis analyser give take sounds like similar artists styles moods popularity biographies reviews ratings texts Wikipedia dials heavy energy gigs concerts artists pictures headers logos fanart popular figures counts map gaps library shape',
              },
            ],
          },
          {
            slug: 'services',
            label: 'Services',
            who: 'admin',
            keywords: 'API keys status',
            parts: [
              {
                slug: 'music',
                label: 'Music',
                about:
                  'What the library is looked up with: releases and artists, identifying files by their sound, finding which tracks are covers, and lyrics.',
                keywords:
                  'MusicBrainz contact email User-Agent AcoustID fingerprint Chromaprint fpcalc identify SecondHandSongs cover tracks originals LRCLIB lyrics ListenBrainz popularity',
              },
              {
                slug: 'artwork',
                label: 'Artwork',
                about: 'Artist logos and album covers for Library → Edit (Artist logos and Album covers).',
                keywords: 'fanart.tv logos album cover sources Deezer iTunes Cover Art Archive Tidal image search SearXNG upload',
              },
              {
                slug: 'playlists',
                label: 'Playlists',
                about: 'Importing playlists from Spotify and Tidal links.',
                keywords: 'Spotify Tidal import app client',
              },
              {
                slug: 'gigs',
                label: 'Gigs',
                about: 'Upcoming gigs near people (Gigs → Upcoming), and importing the ones they went to.',
                keywords: 'JamBase Ticketmaster Data Thistle setlist.fm concerts events tickets API key',
              },
              {
                slug: 'plugins',
                label: 'Plugins',
                about:
                  'Sources other people describe, for gigs, album ratings, lyrics, texts, news, and pictures: added from the plugin index, an address, or a file.',
                keywords:
                  'plugins plugin sources add install manifest JSON index update gigs concerts album ratings scores lyrics texts biographies news pictures covers logos',
              },
              {
                slug: 'other',
                label: 'Other',
                about:
                  'Music news for Play’s news widgets, Last.fm for scrobbling and popularity, Lidarr for adding music, and where this server is, for scrobbles at home on the map.',
                keywords:
                  'music news feeds RSS Last.fm API key shared secret Lidarr download monitor where this server is public IP address home network map location ipify VPN',
              },
            ],
          },
          {
            slug: 'backup',
            label: 'Backup',
            who: 'admin',
            keywords: 'back up backups restore download copy database export safe schedule every day week sonic analysis',
          },
          {
            slug: 'tailscale',
            label: 'Tailscale',
            who: 'admin',
            keywords: 'tailnet remote access HTTPS certificate Serve Funnel internet ts.net',
          },
        ],
      },
    ],
  },
  {
    slug: 'explore',
    label: 'Explore',
    groups: [
      {
        name: '',
        pages: [
          {
            slug: 'playlist-images',
            label: 'Playlist images',
            who: 'owner',
            parts: [
              {
                slug: 'general',
                label: 'General',
                keywords: 'playlist cover image artwork preset editor preview font colours gradient pattern artist photo fanart.tv gigs',
                about:
                  'The styles people can choose from for their playlist images. The default is used for playlists created in one click (the word cloud, covers), and one is used for pre- and post-gig playlists.',
              },
              { slug: 'services', label: 'Services', keywords: 'Unsplash photos API key' },
            ],
          },
          {
            slug: 'fonts',
            label: 'Fonts',
            who: 'admin',
            keywords: 'text logo fonts artist logos',
            parts: [
              { slug: 'installed', label: 'Installed', keywords: 'offered fonts list remove' },
              { slug: 'google', label: 'Google Fonts', keywords: 'add fonts Google' },
            ],
          },
          {
            slug: 'games',
            label: 'Games',
            parts: [{ slug: 'intro', label: 'Guess the intro', keywords: 'game rounds guesses seconds playlist popularity' }],
          },
        ],
      },
    ],
  },
  {
    slug: 'play',
    label: 'Play',
    groups: [
      {
        name: '',
        pages: [
          {
            slug: 'player',
            label: 'Player',
            parts: [
              {
                slug: 'taps',
                label: 'Tapping and holding',
                about: 'What a click, a tap or a hold on a cover or a track does in Play.',
                keywords: 'play 1-tap 2-tap tap quick menu click hold long press swap',
              },
              {
                slug: 'audio',
                label: 'Audio',
                about: 'How tracks reach you and what they sound like: the quality, the equaliser and the loudness.',
                keywords:
                  'sound quality mobile data AAC hi-res FLAC loudness levelling ReplayGain preamp limiter headroom DSD downmix stereo equaliser EQ',
              },
              {
                slug: 'radios',
                label: 'Radios and MOAR!',
                keywords: 'radio bridge roadie dj tracks between close enough moar deep cuts favourites',
              },
              {
                slug: 'fades',
                label: 'Fades and skipping',
                keywords: 'smooth fades sweet fades crossfade fade length skip next long press hold',
              },
              {
                slug: 'autoplay',
                label: 'Autoplay and history',
                about: 'What plays when your music ends, and whether what you play is scrobbled.',
                keywords: 'autoplay next album recently played history scrobble private record staging',
              },
            ],
          },
          {
            slug: 'layout',
            label: 'Layout',
            keywords:
              'sidebar mini player size cover side track list flip play mode now playing lyrics icons track previews play button sorting artists ignore articles the sort order',
          },
          { slug: 'casting', label: 'Casting', keywords: 'cast chromecast airplay tv receiver' },
          {
            slug: 'links',
            label: 'Public links',
            keywords: 'share sharing broadcast listen along on air public links bandwidth expiry mix tape cd',
          },
          {
            slug: 'shortcuts',
            label: 'Keyboard shortcuts',
            keywords: 'keyboard keys shortcuts hotkeys space',
            about:
              'These work on every page, except while you’re typing. To change one, choose Change, then press the new keys (a second key straight after makes a pair, like G then H). Esc cancels. If another shortcut already uses those keys, the two are swapped.',
          },
        ],
      },
    ],
  },
  {
    slug: 'you',
    label: 'You',
    groups: [
      {
        name: '',
        pages: [
          {
            slug: 'profile',
            label: 'Profile',
            keywords:
              'your profile scrobbles ratings gigs been to notifications achievements phone start page open on home screen install my library radios stray degrees',
          },
          {
            slug: 'appearance',
            label: 'Appearance',
            keywords:
              'theme light dark system style soft pop your own colours from what’s playing background album covers blur accent colour fonts typeface headings text',
          },
          {
            slug: 'account',
            label: 'Account',
            parts: [
              {
                slug: 'general',
                label: 'General',
                keywords:
                  'password passkey passkeys sign in Cloudflare Access linked sign-in link unlink sessions signed in devices sign out iPhone desktop app',
              },
              {
                slug: 'scrobbling',
                label: 'Scrobbling',
                keywords: 'Last.fm ListenBrainz Maloja Koito Multi-Scrobbler Libre.fm scrobble scrobbles send plays skips',
              },
              { slug: 'tokens', label: 'Tokens', keywords: 'app passwords API tokens Subsonic clients' },
              { slug: 'news', label: 'News feeds', who: 'news', keywords: 'personal news feeds RSS widgets' },
            ],
          },
          {
            slug: 'data',
            label: 'Import & Export',
            keywords: 'download backup',
            parts: [
              {
                slug: 'scrobbles',
                label: 'Scrobbles',
                about: 'Your listening history: import your scrobbles, export them all in one file, or remove them.',
                keywords: 'listening history plays from Plex Last.fm ListenBrainz import export JSONL download delete remove',
              },
              {
                slug: 'gigs',
                label: 'Gigs',
                about: 'The gigs you’ve been to: import them from setlist.fm, a spreadsheet, or a calendar, and export them again.',
                keywords: 'setlist.fm spreadsheet CSV calendar ICS',
              },
              {
                slug: 'library',
                label: 'Library',
                about: 'Export your library with your ratings and play counts, to keep or to use elsewhere.',
                keywords: 'ratings scrobbles plays CSV JSON download',
              },
            ],
          },
        ],
      },
    ],
  },
  {
    slug: 'about',
    label: 'About',
    groups: [
      {
        name: '',
        pages: [
          { slug: 'about', label: 'About', keywords: 'version release notes update check newer show me around tour' },
          { slug: 'jobs', label: 'Jobs', keywords: 'active queued running waiting finished queue stop worker' },
        ],
      },
    ],
  },
]

const allowed = (who: Who | undefined, seen: Seen) =>
  !who ||
  (who === 'admin' && seen.admin) ||
  (who === 'owner' && seen.owner) ||
  (who === 'owner-admin' && seen.owner && seen.admin) ||
  (who === 'plex' && (seen.plex || seen.admin)) ||
  (who === 'news' && seen.news)

/** The tabs as this person has them: without the pages and parts that aren't for them, and
 * without a tab that's left empty. */
export function settingsTabs(seen: Seen): Tab[] {
  return TABS.map((tab) => ({
    ...tab,
    groups: tab.groups
      .map((g) => ({
        ...g,
        pages: g.pages
          .filter((p) => allowed(p.who, seen))
          .map((p) => (p.parts ? { ...p, parts: p.parts.filter((c) => allowed(c.who, seen)) } : p))
          .filter((p) => !p.parts || p.parts.length > 0),
      }))
      .filter((g) => g.pages.length > 0),
  })).filter((tab) => tab.groups.length > 0)
}

/** A page's address (a page with parts opens on its first). */
export const settingsTo = (tab: TabSlug, page: string, part?: string) => `/settings/${tab}/${page}${part ? `/${part}` : ''}`

/** A page as the sidebars and the search have it. */
export type Section = { to: string; label: string; end?: boolean; keywords?: string; about?: string; children?: Section[] }
export type Group = { name: string; sections: Section[] }

/** A tab's groups of pages, for its sidebar. */
export function tabGroups(tab: Tab): Group[] {
  return tab.groups.map((g) => ({
    name: g.name,
    sections: g.pages.map((p) => ({
      to: settingsTo(tab.slug, p.slug),
      label: p.label,
      keywords: p.keywords,
      about: p.about,
      children: p.parts?.map((c) => ({
        to: settingsTo(tab.slug, p.slug, c.slug),
        label: c.label,
        keywords: c.keywords,
        about: c.about,
      })),
    })),
  }))
}

/** What the search looks through from a tab: its own pages first, then each other tab's
 * under the tab's name. */
export function searchable(tabs: Tab[], current: TabSlug): Group[] {
  const own = tabs.find((t) => t.slug === current)
  return [
    ...(own ? tabGroups(own).map((g) => ({ ...g, name: g.name || own.label })) : []),
    ...tabs.filter((t) => t.slug !== current).map((t) => ({ name: t.label, sections: tabGroups(t).flatMap((g) => g.sections) })),
  ]
}

/** Where the addresses from before the settings were sorted into these tabs lead now
 * (bookmarks, links in old notifications, an installed app's start page): another settings
 * page, or (from "/") a page outside the settings. */
// (A tab's own address, such as "common", is never here: it's the tab's link.)
const MOVED: Record<string, string> = {
  'common/look': 'you/appearance',
  'common/music': 'common/library/folders',
  'common/news': 'you/account/news',
  appearance: 'you/appearance',
  player: 'play/player/taps',
  'player/playing': 'play/player/taps',
  'player/playing/taps': 'play/player/taps',
  'player/playing/autoplay': 'play/player/autoplay',
  'player/playing/sound': 'play/player/audio',
  'player/fades': 'play/player/fades',
  'player/radios': 'play/player/radios',
  'player/layout': 'play/layout',
  'player/casting': 'play/casting',
  'player/links': 'play/links',
  'player/shortcuts': 'play/shortcuts',
  listening: 'you/data/scrobbles',
  scrobbling: 'you/account/scrobbling',
  connections: 'you/account/scrobbling',
  services: 'common/services/music',
  'services/history': 'common/services/other',
  'services/gigs': 'common/services/gigs',
  'services/playlists': 'common/services/playlists',
  'services/artwork': 'common/services/artwork',
  'services/lidarr': 'common/services/other',
  'services/news': 'common/services/other',
  'services/covers': 'common/services/music',
  'services/files': 'common/services/music',
  'services/musicbrainz': 'common/services/music',
  users: 'common/users/general',
  export: 'you/data/scrobbles',
  'export/history': 'you/data/scrobbles',
  'export/library': 'you/data/library',
  'export/gigs': 'you/data/gigs',
  'export/logos': 'common/library/tools',
  'common/plex': 'common/library/tools',
  artwork: 'explore/fonts/installed',
  fonts: 'explore/fonts/installed',
  'fonts/offered': 'explore/fonts/installed',
  'fonts/add': 'explore/fonts/google',
  files: 'common/library/folders',
  'files/scan': 'common/library/folders',
  'files/unknown': '/library/edit/tags/unknown',
  'common/library/scans': '/library/edit/tags/unknown',
  'common/library/unknown': '/library/edit/tags/unknown',
  'files/history': '/library/edit/tags/history',
  'common/library/history': '/library/edit/tags/history',
  'new-music': 'common/library/folders',
  'playlist-images': 'explore/playlist-images/general',
  game: 'explore/games/intro',
  jobs: 'about/jobs',
  library: 'common/library/tuning',
  tailscale: 'common/tailscale',
  'other-servers': 'common/network/general',
  metadata: 'common/network/metadata',
  sonic: 'common/sonic/general',
}

/** The page an address under /settings shows (`rest`: what follows "/settings/"): the tab,
 * the page and its part, or where to go instead (an old address, a page that isn't this
 * person's, a page with parts and none named). */
export function findSettings(tabs: Tab[], rest: string): { tab: Tab; page: Page; part?: Part } | { to: string } {
  const path = rest.replace(/^\/+|\/+$/g, '')
  const first = () => {
    const tab = tabs[0]
    const page = tab.groups[0].pages[0]
    return { to: settingsTo(tab.slug, page.slug, page.parts?.[0].slug) }
  }
  if (path in MOVED) return { to: MOVED[path].startsWith('/') ? MOVED[path] : `/settings/${MOVED[path]}` }
  const [tabSlug, pageSlug, partSlug] = path.split('/')
  const tab = tabs.find((t) => t.slug === tabSlug)
  if (!tab) return first()
  const pages = tab.groups.flatMap((g) => g.pages)
  const page = pages.find((p) => p.slug === pageSlug)
  if (!page) return { to: settingsTo(tab.slug, pages[0].slug, pages[0].parts?.[0].slug) }
  if (!page.parts) return partSlug ? { to: settingsTo(tab.slug, page.slug) } : { tab, page }
  const part = page.parts.find((c) => c.slug === partSlug)
  return part ? { tab, page, part } : { to: settingsTo(tab.slug, page.slug, page.parts[0].slug) }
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
  `relative z-[1] block rounded-lg px-3 py-1.5 text-sm transition-colors ${isActive ? 'font-medium text-text' : 'text-muted hover:text-text'}`
/** The background behind the settings page you're on: one, sliding from page to page. */
export const SETTINGS_LINK_ON = 'pop-on rounded-lg bg-surface-2'
export const settingsSubLink = ({ isActive }: { isActive: boolean }) =>
  `block rounded-md px-2 py-1 text-sm ${isActive ? 'font-medium text-accent' : 'text-muted hover:text-text'}`
