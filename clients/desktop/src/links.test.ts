import { describe, expect, it } from 'vitest'
import { linkFrom, publicLink, sharedLink } from './links'

const TOKEN = 'abcDEF-123_xyz'
const PAGE = `https://music.example.com/s/${TOKEN}`

describe('a public link opened in the app', () => {
  it('is the page’s address and its token', () => {
    expect(sharedLink(`humpback://shared?link=${encodeURIComponent(PAGE)}`)).toEqual({ link: PAGE, token: TOKEN, live: false })
  })
  it('can be a broadcast’s', () => {
    const page = `https://music.example.com/live/${TOKEN}`
    expect(sharedLink(`humpback://shared?link=${encodeURIComponent(page)}`)).toEqual({ link: page, token: TOKEN, live: true })
  })
  it('keeps only the page’s own address', () => {
    expect(publicLink(`https://name:word@music.example.com:8443/s/${TOKEN}/?next=x#y`)).toEqual({
      link: `https://music.example.com:8443/s/${TOKEN}`,
      token: TOKEN,
      live: false,
    })
  })
  it('is nothing else', () => {
    for (const address of [
      `http://music.example.com/s/${TOKEN}`,
      `https://music.example.com/login?s=/s/${TOKEN}`,
      `https://music.example.com/s/${TOKEN}/more`,
      `https://music.example.com/live/${TOKEN}/more`,
      `https://music.example.com/gigs/live/${TOKEN}`,
      'https://music.example.com/s/short',
      'file:///s/abcDEF-123_xyz',
      'javascript:alert(1)',
      'nonsense',
      null,
      7,
    ])
      expect(publicLink(address)).toBeNull()
    expect(sharedLink('humpback://now-playing')).toBeNull()
    expect(sharedLink('humpback://shared')).toBeNull()
    expect(sharedLink(PAGE)).toBeNull()
  })
  it('comes on the command line on Windows and Linux', () => {
    expect(linkFrom(['Humpback.exe', '--flag', 'humpback://shared?link=x'])).toBe('humpback://shared?link=x')
    expect(linkFrom(['Humpback.exe'])).toBeNull()
  })
})
