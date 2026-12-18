/** Which app asked: the desktop app, or the iPhone app. */
export type AppKind = 'desktop' | 'iphone'

/** Where the iPhone app takes the code back. Safari's sign-in sheet (ASWebAuthenticationSession)
 * hands this address only to the app that opened the sheet, and the code is no use without the
 * app's secret anyway. */
export const IPHONE_BACK = 'humpback://signed-in'

/** What an app sends the browser to /app-sign-in with: its challenge (the hash of a secret it
 * keeps), a word of its own to know the answer by, and where the code goes back. The desktop app
 * listens on the computer (`port`); the iPhone app says `app=iphone` and gets the code at
 * IPHONE_BACK. Null: not a link from an app. */
export function appSignInRequest(search: string): { challenge: string; state: string; app: AppKind; back: string } | null {
  const query = new URLSearchParams(search)
  const challenge = query.get('challenge') ?? ''
  const state = query.get('state') ?? ''
  if (!/^[A-Za-z0-9_-]{43}$/.test(challenge) || !/^[A-Za-z0-9_-]{16,64}$/.test(state)) return null
  if (query.get('app') === 'iphone') {
    if (query.has('port')) return null
    return { challenge, state, app: 'iphone', back: IPHONE_BACK }
  }
  const port = Number(query.get('port'))
  if (!Number.isInteger(port) || port < 1024 || port > 65535) return null
  return { challenge, state, app: 'desktop', back: `http://127.0.0.1:${port}/signed-in` }
}
