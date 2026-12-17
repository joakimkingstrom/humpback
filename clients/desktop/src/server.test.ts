import { describe, expect, it } from 'vitest'
import { checkServer, onServer, opensOutside, serverAddress, SignInTrip, awayFromServer } from './server'

describe('serverAddress', () => {
  it('makes what you type into an origin: https for a name, http for a local address', () => {
    expect(serverAddress('music.example.com')).toBe('https://music.example.com')
    expect(serverAddress('  https://music.example.com/play/tracks  ')).toBe('https://music.example.com')
    expect(serverAddress('192.168.1.5:8080')).toBe('http://192.168.1.5:8080')
    expect(serverAddress('localhost:5173')).toBe('http://localhost:5173')
    expect(serverAddress('nas:8080')).toBe('http://nas:8080')
    expect(serverAddress('humpback.local')).toBe('http://humpback.local')
    expect(serverAddress('http://music.example.com')).toBe('http://music.example.com')
  })
  it('says what’s wrong with what isn’t an address', () => {
    expect(() => serverAddress('')).toThrow('Type your server’s address.')
    expect(() => serverAddress('ftp://music.example.com')).toThrow('http:// or https://')
    expect(() => serverAddress('https://')).toThrow('isn’t an address')
  })
})

describe('checkServer', () => {
  const answer = (status: number, body: unknown) => async () => new Response(JSON.stringify(body), { status })
  it('knows a Humpback server by its health (its version), even with its database down', async () => {
    await expect(checkServer('https://m.example', answer(200, { status: 'ok', version: '0.2.1320' }))).resolves.toEqual({
      version: '0.2.1320',
    })
    await expect(checkServer('https://m.example', answer(503, { status: 'degraded', version: '0.2.1320' }))).resolves.toEqual({
      version: '0.2.1320',
    })
  })
  it('says so when nothing answers, or something else does', async () => {
    await expect(checkServer('https://m.example', async () => Promise.reject(new Error('ENOTFOUND')))).rejects.toThrow(
      'Nothing answered at https://m.example',
    )
    await expect(checkServer('https://m.example', answer(200, { hello: 'world' }))).rejects.toThrow('isn’t a Humpback server')
    await expect(checkServer('https://m.example', answer(404, { version: '1' }))).rejects.toThrow('isn’t a Humpback server')
    await expect(checkServer('https://m.example', async () => new Response('<html>', { status: 200 }))).rejects.toThrow(
      'isn’t a Humpback server',
    )
  })
})

describe('where links go', () => {
  it('keeps your server’s pages in the app; other web links go to the browser', () => {
    expect(onServer('https://m.example/play/tracks', 'https://m.example')).toBe(true)
    expect(onServer('https://m.example.evil.com/', 'https://m.example')).toBe(false)
    expect(onServer('http://m.example/', 'https://m.example')).toBe(false)
    expect(opensOutside('https://en.wikipedia.org/')).toBe(true)
    expect(opensOutside('mailto:a@example.com')).toBe(true)
    expect(opensOutside('file:///etc/passwd')).toBe(false)
    expect(opensOutside('javascript:alert(1)')).toBe(false)
  })
})

describe('signing in on another site', () => {
  const server = 'https://m.example'
  const trip = () => new SignInTrip(() => server)

  it('lets the sign-in provider your server sends the window to stay in it, till it’s back', () => {
    const t = trip()
    t.starts(`${server}/api/auth/oidc/start?after=%2Fplay`)
    t.redirected('https://auth.example.com/authorize?client_id=x')
    // (The provider's own pages: its form, a second step.)
    expect(t.mayGo('https://auth.example.com/login')).toBe(true)
    t.starts('https://auth.example.com/login')
    t.redirected(`${server}/api/auth/oidc/callback?code=1`)
    t.arrived(`${server}/play`)
    expect(t.mayGo('https://auth.example.com/login')).toBe(false)
  })

  it('does the same for Cloudflare Access in front of your server', () => {
    const t = trip()
    t.starts(`${server}/play`)
    t.redirected('https://team.cloudflareaccess.com/cdn-cgi/access/login/m.example')
    expect(t.mayGo('https://team.cloudflareaccess.com/cdn-cgi/access/callback')).toBe(true)
  })

  it('starts only from a redirect by your server: never a link, nor a redirect elsewhere', () => {
    const t = trip()
    expect(t.mayGo('https://auth.example.com/login')).toBe(false)
    t.starts('https://elsewhere.example/')
    t.redirected('https://auth.example.com/login')
    expect(t.mayGo('https://auth.example.com/login')).toBe(false)
    t.starts(`${server}/api/auth/oidc/start`)
    t.redirected('javascript:alert(1)')
    expect(t.mayGo('javascript:alert(1)')).toBe(false)
  })

  it('is over when the window’s back at the connect screen', () => {
    const t = trip()
    t.starts(`${server}/play`)
    t.redirected('https://team.cloudflareaccess.com/login')
    t.arrived('file:///app/connect/index.html')
    expect(t.mayGo('https://team.cloudflareaccess.com/login')).toBe(false)
  })
})

describe('awayFromServer', () => {
  it('is a web page off your server: a sign-in page, where the app goes back and forward', () => {
    const server = 'https://music.example.com'
    expect(awayFromServer('https://team.cloudflareaccess.com/cdn-cgi/access/login', server)).toBe(true)
    expect(awayFromServer('https://accounts.google.com/o/oauth2/auth', server)).toBe(true)
    expect(awayFromServer('https://music.example.com/login', server)).toBe(false) // Play does
    expect(awayFromServer('file:///connect/index.html', server)).toBe(false)
    expect(awayFromServer('https://accounts.google.com/', null)).toBe(false)
  })
})
