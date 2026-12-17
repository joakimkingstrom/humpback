/** What the desktop app sends the browser to /app-sign-in with: its challenge (the hash of a secret it
 * keeps), where on the computer it listens for the code, and a word of its own to know it by.
 * Null: not a link from the app. */
export function appSignInRequest(search: string): { challenge: string; port: number; state: string } | null {
  const query = new URLSearchParams(search)
  const challenge = query.get('challenge') ?? ''
  const port = Number(query.get('port'))
  const state = query.get('state') ?? ''
  if (!/^[A-Za-z0-9_-]{43}$/.test(challenge) || !/^[A-Za-z0-9_-]{16,64}$/.test(state)) return null
  if (!Number.isInteger(port) || port < 1024 || port > 65535) return null
  return { challenge, port, state }
}
