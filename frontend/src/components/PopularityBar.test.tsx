import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { describePopularity } from '../popularity'
import { PopularityBar } from './PopularityBar'

afterEach(cleanup)

test('says where it is among the rest, and who counted how many', () => {
  expect(describePopularity(87.6, 'artist', { lastfm: 2_345_678, listenbrainz: 12 })).toBe(
    'More popular than about 87% of the artist’s tracks\nLast.fm: 2.3M listeners\nListenBrainz: 12 listeners',
  )
  // (Never more popular than all: it's one of them.)
  expect(describePopularity(100, 'track')).toBe('More popular than about 99% of the library’s tracks')
  expect(describePopularity(0.4, 'album')).toBe('Among the least popular of the library’s albums')
  expect(describePopularity(50, 'person', { lastfm: 5000 })).toContain('Last.fm: 5K listeners, top tracks added up')
  expect(describePopularity(50, 'artist', { listenbrainz: 1 })).toContain('ListenBrainz: 1 listener')
  expect(describePopularity(null, 'artist')).toBe('')
})

test('a bar as long as its place, with the words in its tooltip', async () => {
  render(<PopularityBar value={60} among="artist" lastfm={900} />)
  const bar = screen.getByRole('img', { name: /More popular than about 60%/ })
  expect(bar.firstElementChild).toHaveStyle({ width: '60%' })
  fireEvent.mouseEnter(bar.parentElement!)
  expect(await screen.findByRole('tooltip')).toHaveTextContent('Last.fm: 900 listeners')
})

test('a dash where nobody has counted', () => {
  render(<PopularityBar value={null} among="artist" />)
  expect(screen.queryByRole('img')).not.toBeInTheDocument()
  expect(screen.getByText('–')).toBeInTheDocument()
})
