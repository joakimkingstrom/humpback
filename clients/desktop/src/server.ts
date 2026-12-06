/**
 * Your server: the address as typed made into one the app can use, and a check that a
 * Plekstender server answers there.
 */

/** "music.example.com" → "https://music.example.com"; "192.168.1.5:8080" → "http://…" (a
 * local address is usually plain http). Only the origin is kept: Play is at its /play.
 * Throws with a message to show for what isn't an address. */
export function serverAddress(typed: string): string {
  const text = typed.trim()
  if (!text) throw new Error('Type your server’s address.')
  const local = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|\[?::1\]?|[^.:/]+(:\d+)?$|[^/]*\.local(:\d+)?(\/|$))/i
  const withScheme = /^[a-z][a-z\d+.-]*:\/\//i.test(text) ? text : `${local.test(text) ? 'http' : 'https'}://${text}`
  let url: URL
  try {
    url = new URL(withScheme)
  } catch {
    throw new Error('That isn’t an address. It looks like music.example.com, or 192.168.1.5:8080.')
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') throw new Error('The address starts with http:// or https://.')
  if (!url.hostname) throw new Error('That isn’t an address. It looks like music.example.com, or 192.168.1.5:8080.')
  return url.origin
}

export type Health = { version: string }

/** Ask the server at `origin` who it is. Resolves with its version, or throws with a message
 * to show. (`get` is fetch: the app passes its own, the tests a fake.) */
export async function checkServer(origin: string, get: (url: string) => Promise<Response>): Promise<Health> {
  let response: Response
  try {
    response = await get(`${origin}/api/health`)
  } catch {
    throw new Error(`Nothing answered at ${origin}. Is the address right, and is the server running?`)
  }
  const body: unknown = await response.json().catch(() => null)
  const version = body && typeof body === 'object' && 'version' in body ? (body as { version: unknown }).version : null
  // (503: its database is down, but it is Plekstender: Play says what's wrong.)
  if (typeof version !== 'string' || (!response.ok && response.status !== 503))
    throw new Error(`Something answered at ${origin}, but it isn’t a Plekstender server.`)
  return { version }
}

/** Whether `url` is on your server (Play's own pages), so it opens in the app's window. */
export function onServer(url: string, origin: string): boolean {
  try {
    return new URL(url).origin === origin
  } catch {
    return false
  }
}

/** Plex's sign-in (app.plex.tv): opened in a small window of the app's own, as Play's
 * sign-in opens it in a popup, so the server sees it finish. */
export function isPlexSignIn(url: string): boolean {
  try {
    const u = new URL(url)
    return u.protocol === 'https:' && (u.hostname === 'plex.tv' || u.hostname.endsWith('.plex.tv'))
  } catch {
    return false
  }
}

/** Links elsewhere open in your browser: only web addresses (and mail), nothing else. */
export function opensOutside(url: string): boolean {
  try {
    return ['https:', 'http:', 'mailto:'].includes(new URL(url).protocol)
  } catch {
    return false
  }
}
