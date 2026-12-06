import { describe, expect, it } from 'vitest'
import { compareVersions, feedFor, newerRelease, updateLabel } from './updates'

const release = (tag: string, extra: object = {}) => ({
  tag_name: tag,
  draft: false,
  prerelease: false,
  html_url: `https://github.com/joakimkingstrom/plekstender/releases/tag/${tag}`,
  ...extra,
})

describe('updates', () => {
  it('compares versions as numbers', () => {
    expect(compareVersions('0.10.0', '0.9.9')).toBe(1)
    expect(compareVersions('1.0.0', '1.0.0')).toBe(0)
    expect(compareVersions('0.1.0', '0.1.1')).toBe(-1)
  })

  it('finds the newest desktop release among the server’s', () => {
    const list = [
      release('v0.1.300'),
      release('desktop-v0.2.0'),
      release('v0.1.299'),
      release('desktop-v0.10.0'),
      release('desktop-v0.1.0'),
    ]
    expect(newerRelease(list, '0.1.0')).toEqual({
      version: '0.10.0',
      tag: 'desktop-v0.10.0',
      page: 'https://github.com/joakimkingstrom/plekstender/releases/tag/desktop-v0.10.0',
    })
  })

  it('passes over drafts and pre-releases, and what isn’t newer', () => {
    expect(newerRelease([release('desktop-v0.3.0', { draft: true }), release('desktop-v0.4.0', { prerelease: true })], '0.1.0')).toBeNull()
    expect(newerRelease([release('desktop-v0.1.0')], '0.1.0')).toBeNull()
    expect(newerRelease([release('desktop-v0.0.9')], '0.1.0')).toBeNull()
    expect(newerRelease({ message: 'API rate limit exceeded' }, '0.1.0')).toBeNull()
    expect(newerRelease([release('desktop-v0.2.0-beta.1'), null, 'x'], '0.1.0')).toBeNull()
  })

  it('only links to the repository’s own pages', () => {
    expect(newerRelease([release('desktop-v0.2.0', { html_url: 'https://example.com/evil' })], '0.1.0')?.page).toBe(
      'https://github.com/joakimkingstrom/plekstender/releases/tag/desktop-v0.2.0',
    )
  })

  it('updates from the release’s own files', () => {
    expect(feedFor('desktop-v0.2.0')).toBe('https://github.com/joakimkingstrom/plekstender/releases/download/desktop-v0.2.0')
  })

  it('says what’s happening in the menu', () => {
    expect(updateLabel({ kind: 'idle' })).toBeNull()
    expect(updateLabel({ kind: 'ready', version: '0.2.0' })).toBe('Restart to update to 0.2.0')
    expect(updateLabel({ kind: 'download', version: '0.2.0', page: 'x' })).toBe('Download Plekstender 0.2.0…')
  })
})
