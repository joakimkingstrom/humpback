import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test, vi } from 'vitest'
import { AlbumArtistButtons, AlbumArtists } from './AlbumArtists'

const one = { artist_item_key: 1, artist_title: 'One', artists: [] }
const split = {
  ...one,
  artists: [
    { item_key: 1, title: 'One' },
    { item_key: 2, title: 'Two' },
  ],
}

test('an album links to its artist, a split release to each of them', () => {
  const { rerender, container } = render(<AlbumArtists libraryId={3} album={one} />, {
    wrapper: MemoryRouter,
  })
  expect(screen.getByRole('link', { name: 'One' })).toHaveAttribute('href', '/library/artists/1')
  rerender(<AlbumArtists libraryId={3} album={split} />)
  expect(container).toHaveTextContent('One / Two')
  expect(screen.getByRole('link', { name: 'Two' })).toHaveAttribute('href', '/library/artists/2')
})

test('the buttons say whose page', () => {
  const onArtist = vi.fn()
  render(<AlbumArtistButtons album={split} onArtist={onArtist} />)
  screen.getByRole('button', { name: 'Two' }).click()
  expect(onArtist).toHaveBeenCalledWith(2)
})
