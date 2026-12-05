/** The kinds of outside services, each its own page under Settings → Services. */
export const SERVICE_KINDS = [
  { slug: 'gigs', title: 'Gigs', about: 'Upcoming gigs near people (Gigs → Upcoming), and importing the ones they went to.' },
  {
    slug: 'playlists',
    title: 'Playlists',
    about: 'Importing playlists from Spotify and Tidal links, and Unsplash photos for playlist images.',
  },
  { slug: 'artwork', title: 'Artwork', about: 'Artist logos and album covers for Library → Edit (Artist pics and Album covers).' },
  { slug: 'lidarr', title: 'Lidarr', about: 'Adding albums and artists to Lidarr, from Library → Explore (New releases and Discover).' },
  { slug: 'news', title: 'News', about: 'Music news for Play’s news widgets: switched on here, from feeds you choose.' },
  { slug: 'covers', title: 'Covers', about: 'Which tracks are covers, and whose track they are (“Cover of …” on track rows).' },
  {
    slug: 'files',
    title: 'Identifying files',
    about: 'Recognising music files by how they sound (Settings → Music files → Unknown files).',
  },
  {
    slug: 'musicbrainz',
    title: 'MusicBrainz',
    about: 'Releases, where artists are from, album covers, and the tag editor all look things up on MusicBrainz.',
  },
] as const

export type ServiceKind = (typeof SERVICE_KINDS)[number]['slug']

/** The parts of Settings → Export & import, each its own page. Artist logos are for server owners. */
export const EXPORT_PARTS = [
  {
    slug: 'history',
    title: 'History',
    about: 'Bring your plays in from Last.fm or ListenBrainz, or take them all out in one file.',
    owners: false,
  },
  {
    slug: 'library',
    title: 'Library',
    about: 'Your library with your ratings and play counts, to keep or to use elsewhere.',
    owners: false,
  },
  {
    slug: 'gigs',
    title: 'Gigs',
    about: 'The gigs you’ve been to: in from setlist.fm, a spreadsheet, or a calendar, and out again.',
    owners: false,
  },
  { slug: 'logos', title: 'Artist logos', about: 'Logo packs: the logos you’ve picked, to move to another server or share.', owners: true },
] as const

export type ExportPart = (typeof EXPORT_PARTS)[number]['slug']
