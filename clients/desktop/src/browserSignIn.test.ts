import { describe, expect, it } from 'vitest'
import { challengeFor, isAccessPage, startBrowserSignIn } from './browserSignIn'

describe('signing in from the browser', () => {
  it('makes PKCE’s S256 challenge, as openssl does', () => {
    expect(challengeFor('dBjftJeZ4CVP-mJ0r0xR6c7EqCcPmrebKkh7a3k-gFk')).toBe('lOTDQhUyOJd46iaj98Fn_xiJYJ1mbH82TlfQaukEbLc')
  })

  it('opens the server’s page, and takes the code the browser brings back', async () => {
    let opened = ''
    const signIn = startBrowserSignIn('https://music.example.com', async (url) => void (opened = url))
    await expect.poll(() => opened).not.toBe('')
    const page = new URL(opened)
    expect(page.origin + page.pathname).toBe('https://music.example.com/app-sign-in')
    const port = page.searchParams.get('port')
    const state = page.searchParams.get('state')!
    // (Another sign-in's state is turned away, and the app keeps waiting.)
    const stranger = await fetch(`http://127.0.0.1:${port}/signed-in?code=abcdefghijklmnopqrst&state=nope`)
    expect(stranger.status).toBe(400)
    const back = await fetch(`http://127.0.0.1:${port}/signed-in?code=abcdefghijklmnopqrst&state=${state}`)
    expect(back.status).toBe(200)
    expect(await back.text()).toContain('You’re signed in to the app')
    const result = await signIn.done
    expect(result).toMatchObject({ code: 'abcdefghijklmnopqrst' })
    // The secret is the one the challenge was made from.
    expect(challengeFor((result as { secret: string }).secret)).toBe(page.searchParams.get('challenge'))
  })

  it('stops waiting when cancelled, or when it’s been too long', async () => {
    const cancelled = startBrowserSignIn('https://music.example.com', async () => undefined)
    cancelled.cancel()
    expect(await cancelled.done).toBeNull()
    const slow = startBrowserSignIn('https://music.example.com', async () => undefined, 20)
    expect(await slow.done).toEqual({ problem: 'Signing in in your browser took too long. Try again.' })
  })

  it('says so when the browser doesn’t open', async () => {
    const signIn = startBrowserSignIn('https://music.example.com', async () => Promise.reject(new Error('no')))
    expect(await signIn.done).toEqual({ problem: 'Your browser didn’t open. Try again.' })
  })

  it('knows Cloudflare Access’s sign-in page', () => {
    expect(isAccessPage('https://myteam.cloudflareaccess.com/cdn-cgi/access/login/music.example.com')).toBe(true)
    expect(isAccessPage('https://music.example.com/play')).toBe(false)
    expect(isAccessPage('not a url')).toBe(false)
  })
})
