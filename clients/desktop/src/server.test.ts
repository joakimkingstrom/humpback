import { describe, expect, it } from 'vitest'
import { checkServer, isPlexSignIn, onServer, opensOutside, serverAddress } from './server'

describe('serverAddress', () => {
  it('makes what you type into an origin: https for a name, http for a local address', () => {
    expect(serverAddress('music.example.com')).toBe('https://music.example.com')
    expect(serverAddress('  https://music.example.com/play/tracks  ')).toBe('https://music.example.com')
    expect(serverAddress('192.168.1.5:8080')).toBe('http://192.168.1.5:8080')
    expect(serverAddress('localhost:5173')).toBe('http://localhost:5173')
    expect(serverAddress('nas:8080')).toBe('http://nas:8080')
    expect(serverAddress('plek.local')).toBe('http://plek.local')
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
  it('knows a Plekstender server by its health (its version), even with its database down', async () => {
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
    await expect(checkServer('https://m.example', answer(200, { hello: 'world' }))).rejects.toThrow('isn’t a Plekstender server')
    await expect(checkServer('https://m.example', answer(404, { version: '1' }))).rejects.toThrow('isn’t a Plekstender server')
    await expect(checkServer('https://m.example', async () => new Response('<html>', { status: 200 }))).rejects.toThrow(
      'isn’t a Plekstender server',
    )
  })
})

describe('where links go', () => {
  it('keeps your server’s pages and Plex’s sign-in in the app; other web links go to the browser', () => {
    expect(onServer('https://m.example/play/tracks', 'https://m.example')).toBe(true)
    expect(onServer('https://m.example.evil.com/', 'https://m.example')).toBe(false)
    expect(onServer('http://m.example/', 'https://m.example')).toBe(false)
    expect(isPlexSignIn('https://app.plex.tv/auth#?code=1')).toBe(true)
    expect(isPlexSignIn('http://app.plex.tv/auth')).toBe(false)
    expect(isPlexSignIn('https://plex.tv.evil.com/')).toBe(false)
    expect(opensOutside('https://en.wikipedia.org/')).toBe(true)
    expect(opensOutside('mailto:a@example.com')).toBe(true)
    expect(opensOutside('file:///etc/passwd')).toBe(false)
    expect(opensOutside('javascript:alert(1)')).toBe(false)
  })
})
