/**
 * Public links opened in the app: "Open in Humpback" on a link's page opens
 * `humpback://shared?link=https://music.example.com/s/…`, or `/live/…` for a broadcast. Any page
 * can open such an address, so only one that is a public link's counts. Play is asked first
 * whether it's in the library here; if not, the link's own page shows in a window of the app's
 * (showLink in main.ts). A broadcast always shows there: it's what someone plays now.
 */

/** A public link: its page's address, the token it ends in, and whether it's a broadcast's. */
export type SharedLink = { link: string; token: string; live: boolean }

/** A public link's page, from its address: https, and `/s/` or `/live/` with a token. Null for
 * anything else. Only the page's own address is kept (no query, no name or password). */
export function publicLink(address: unknown): SharedLink | null {
  if (typeof address !== 'string' || address.length > 500) return null
  let url: URL
  try {
    url = new URL(address)
  } catch {
    return null
  }
  const [, kind, token] = /^\/(s|live)\/([A-Za-z0-9_-]{8,64})\/?$/.exec(url.pathname) ?? []
  if (url.protocol !== 'https:' || !token) return null
  return { link: `${url.origin}/${kind}/${token}`, token, live: kind === 'live' }
}

/** The public link in a `humpback://shared?link=…` address (null: it's something else). */
export function sharedLink(address: string): SharedLink | null {
  try {
    const url = new URL(address)
    return url.protocol === 'humpback:' && url.hostname === 'shared' ? publicLink(url.searchParams.get('link')) : null
  } catch {
    return null
  }
}

/** The `humpback://` address the app was started with (Windows and Linux put it on the command
 * line; a Mac sends it as an event). */
export function linkFrom(argv: string[]): string | null {
  return argv.find((a) => a.startsWith('humpback://')) ?? null
}
