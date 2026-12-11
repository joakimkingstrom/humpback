// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

// Humpback's website: what it is, every feature, the services it uses, and its API.
// A static site (a Cloudflare Worker serving files); the API reference reads public/api-reference/openapi.json.
export default defineConfig({
	site: 'https://gethumpback.app',
	integrations: [
		starlight({
			title: 'Humpback',
			description: 'A self-hosted music server and player, for a folder of music of your own or alongside your Plex library: play, rate, keep your listening history, build playlists and mix tapes.',
			// The pick as a picture, the wordmark as text in the app's font (src/styles/plekstender.css).
			logo: { dark: './src/assets/plekstender-mark-dark.svg', light: './src/assets/plekstender-mark-light.svg' },
			favicon: '/favicon.svg',
			customCss: ['@fontsource/bricolage-grotesque/700.css', './src/styles/plekstender.css'],
			// Code boxes wrap long lines instead of scrolling sideways (indents carried onto the wrap).
			expressiveCode: { defaultProps: { wrap: true } },
			social: [{ icon: 'github', label: 'GitHub', href: 'https://github.com/joakimkingstrom/humpback' }],
			lastUpdated: true,
			sidebar: [
				{
					label: 'Getting started',
					items: [
						{ label: 'What it is', slug: 'start/what-it-is' },
						{ label: 'Install', slug: 'start/install' },
						{ label: 'Settings and keys', slug: 'start/configure' },
						{ label: 'Styles and themes', slug: 'start/themes' },
						{ label: 'Accounts and who can sign in', slug: 'start/sign-in' },
						{ label: 'Updating and backups', slug: 'start/updating' },
						{ label: 'On a computer', slug: 'start/desktop' },
						{ label: 'On a phone', slug: 'start/phone' },
						{ label: 'Show me around', slug: 'start/tour' },
					],
				},
				{
					label: 'Your music',
					items: [
						{ label: 'Music folders', slug: 'music/folders' },
						{ label: 'Bringing it over from Plex', slug: 'music/from-plex' },
						{ label: 'Sonic analysis', slug: 'music/analysis' },
						{ label: 'Metadata, your way', slug: 'music/metadata' },
						{ label: 'Other apps', slug: 'music/other-apps' },
					],
				},
				{
					label: "Friends' servers",
					items: [
						{ label: 'Pairing with another server', slug: 'friends/pairing' },
						{ label: 'Sharing a library', slug: 'friends/sharing' },
						{ label: 'Metadata between servers', slug: 'friends/metadata' },
					],
				},
				{
					label: 'Play',
					items: [
						{ label: 'Play mode', slug: 'play/overview' },
						{ label: 'Home', slug: 'play/home' },
						{ label: 'Music news', slug: 'play/news' },
						{ label: 'Library: artists, albums, tracks', slug: 'play/library' },
						{ label: 'Now playing', slug: 'play/now-playing' },
						{ label: 'Today in music', slug: 'play/today' },
						{ label: 'The sidebar and panels', slug: 'play/sidebar' },
						{ label: 'Radios and DJs', slug: 'play/radios' },
						{ label: 'Playlists and Plex mixes', slug: 'play/playlists' },
						{ label: 'Mix tapes, CDs and links', slug: 'play/share' },
						{ label: 'Karaoke and sing-along', slug: 'play/karaoke' },
						{ label: 'Casting and AirPlay', slug: 'play/casting' },
						{ label: 'Keyboard shortcuts', slug: 'play/shortcuts' },
						{ label: 'Player settings', slug: 'play/settings' },
					],
				},
				{
					label: 'Explore',
					items: [
						{ label: 'Library', slug: 'explore/library' },
						{ label: 'Rate and Guess the intro', slug: 'explore/rate' },
						{ label: 'History and stats', slug: 'explore/history' },
						{ label: 'Playlists', slug: 'explore/playlists' },
						{ label: 'Releases, Discover and requests', slug: 'explore/releases' },
						{ label: 'Gigs', slug: 'explore/gigs' },
						{ label: 'Artwork', slug: 'explore/artwork' },
						{ label: 'Music files', slug: 'explore/music-files' },
						{ label: 'Scrobbling and exports', slug: 'explore/scrobbling' },
					],
				},
				{ label: 'Services it uses', slug: 'services' },
				{ label: 'API', slug: 'api' },
			],
		}),
	],
});
