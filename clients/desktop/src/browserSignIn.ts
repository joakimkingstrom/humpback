/**
 * Signing in from your browser, where passkeys and sign-in providers work (the app's window
 * can't use passkeys). The app keeps a secret and opens your server's /app-sign-in page with its
 * hash; once you say yes there, the browser brings a code back to an address on this computer
 * that only the app listens at. Play swaps the code and the secret for a session (backend
 * humpback.auth.app_sign_in): a code caught on the way is no use without the secret.
 */
import { createHash, randomBytes } from 'node:crypto'
import { createServer, type IncomingMessage, type ServerResponse } from 'node:http'
import type { AddressInfo } from 'node:net'

/** What a sign-in in the browser comes to: a code and the secret to swap it with, a problem
 * to show, or null when it was cancelled. */
export type BrowserSignIn = { code: string; secret: string } | { problem: string } | null

/** How long to wait for the browser: time enough to sign in there, Cloudflare Access first. */
export const WAIT = 10 * 60 * 1000

const base64url = (bytes: Buffer) => bytes.toString('base64url')

/** PKCE's S256: the secret's SHA-256, base64url without padding. */
export function challengeFor(secret: string): string {
  return base64url(createHash('sha256').update(secret, 'ascii').digest())
}

/** The page the browser shows once it's brought the code back. */
function page(words: string): string {
  return `<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>Humpback</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1c2c;color:#eaf4f4;font:16px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif}
@media (prefers-color-scheme:light){body{background:#eaf4f4;color:#0b1c2c}}</style></head>
<body><p>${words}</p></body></html>`
}

/** Start a sign-in: listen for the code, then open the browser (`open`) at your server's
 * page. `done` says how it went; `cancel` stops waiting. */
export function startBrowserSignIn(
  server: string,
  open: (url: string) => Promise<void>,
  wait = WAIT,
): { done: Promise<BrowserSignIn>; cancel: () => void } {
  const secret = base64url(randomBytes(48))
  const state = base64url(randomBytes(24))
  let finish: (result: BrowserSignIn) => void = () => undefined
  const done = new Promise<BrowserSignIn>((resolve) => (finish = resolve))
  const listener = createServer((req: IncomingMessage, res: ServerResponse) => {
    const url = new URL(req.url ?? '/', 'http://127.0.0.1')
    const code = url.searchParams.get('code') ?? ''
    const answer = (status: number, words: string) => {
      res.writeHead(status, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' })
      res.end(page(words))
    }
    if (req.method !== 'GET' || url.pathname !== '/signed-in') return answer(404, 'Nothing here.')
    // (Only the sign-in this app started: another's code, or none, is turned away.)
    if (url.searchParams.get('state') !== state || !/^[A-Za-z0-9_-]{16,128}$/.test(code))
      return answer(400, 'This isn’t the sign-in the app is waiting for. Try again from the app.')
    answer(200, 'You’re signed in to the app. You can close this tab.')
    end({ code, secret })
  })
  const timer = setTimeout(() => end({ problem: 'Signing in in your browser took too long. Try again.' }), wait)
  function end(result: BrowserSignIn) {
    clearTimeout(timer)
    listener.close()
    finish(result)
  }
  listener.on('error', () => end({ problem: 'The app couldn’t wait for your browser. Try again.' }))
  listener.listen(0, '127.0.0.1', () => {
    const { port } = listener.address() as AddressInfo
    const query = new URLSearchParams({ challenge: challengeFor(secret), port: String(port), state })
    open(`${server}/app-sign-in?${query}`).catch(() => end({ problem: 'Your browser didn’t open. Try again.' }))
  })
  return { done, cancel: () => end(null) }
}

/** Whether a page is Cloudflare Access's sign-in: then your browser may ask for it too. */
export function isAccessPage(url: string): boolean {
  try {
    const host = new URL(url).hostname
    return host.endsWith('.cloudflareaccess.com')
  } catch {
    return false
  }
}
