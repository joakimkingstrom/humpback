import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { isVariousArtists } from '../format'
import { CoverCollage } from './library'

afterEach(cleanup)

it('knows the name compilations go under', () => {
  expect(isVariousArtists('Various Artists')).toBe(true)
  expect(isVariousArtists(' various ')).toBe(true)
  expect(isVariousArtists('Various Cruelties')).toBe(false)
})

it('makes a picture of four covers, each once', () => {
  render(<CoverCollage serverId={1} covers={['/a', '/b', null, '/a', '/c', '/d', '/e']} title="Various Artists" />)
  const sources = [...screen.getByTestId('cover-collage').querySelectorAll('img')].map((i) => new URL(i.src).searchParams.get('path'))
  expect(sources).toEqual(['/a', '/b', '/c', '/d'])
})

it('shows the one cover there is with fewer than four, and a letter with none', () => {
  const { unmount } = render(<CoverCollage serverId={1} covers={['/a', '/b']} title="Various Artists" />)
  expect(screen.getByTestId('cover-collage').querySelectorAll('img')).toHaveLength(1)
  unmount()
  render(<CoverCollage serverId={1} covers={[null]} title="Various Artists" />)
  expect(screen.queryByTestId('cover-collage')).toBeNull()
  expect(screen.getByText('V')).toBeInTheDocument()
})
