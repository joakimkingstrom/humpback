import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { appLink, OpenInApp } from './OpenInApp'

const agent = (ua: string) => vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(ua)
afterEach(() => vi.restoreAllMocks())

describe('Open in Humpback, on a public link’s page', () => {
  it('opens the page’s own address in the app', () => {
    const link = new URL(appLink('abc_DEF-123', 'https://music.example.com'))
    expect(link.protocol).toBe('humpback:')
    expect(link.searchParams.get('link')).toBe('https://music.example.com/s/abc_DEF-123')
  })

  it('shows where there’s an app, and not in the app itself', () => {
    agent('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)')
    const { rerender } = render(<OpenInApp token="abc" />)
    expect(screen.getByRole('link', { name: 'Open in Humpback' })).toBeTruthy()
    agent('Mozilla/5.0 (Macintosh) HumpbackDesktop/0.2.0')
    rerender(<OpenInApp key="desktop" token="abc" />)
    expect(screen.queryByRole('link')).toBeNull()
    agent('Mozilla/5.0 (Linux; Android 16)')
    rerender(<OpenInApp key="android" token="abc" />)
    expect(screen.queryByRole('link')).toBeNull()
  })
})
