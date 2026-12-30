import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { ArtistNames } from './ArtistNames'

afterEach(cleanup)

const parts = [
  { text: 'Eminem', item_key: 1 },
  { text: ' and ', item_key: null },
  { text: 'Dr. Dre', item_key: 2 },
  { text: ' feat. ', item_key: null },
  { text: 'Snoop Dogg', item_key: 3 },
]
const name = 'Eminem and Dr. Dre feat. Snoop Dogg'

it('links each artist in a name', () => {
  const { container } = render(
    <MemoryRouter>
      <ArtistNames libraryId={1} name={name} itemKey={1} parts={parts} />
    </MemoryRouter>,
  )
  expect(container).toHaveTextContent(name)
  expect(screen.getAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
    ['Eminem', '/library/artists/1'],
    ['Dr. Dre', '/library/artists/2'],
    ['Snoop Dogg', '/library/artists/3'],
  ])
})

it('is buttons for a window that closes, told whose page', () => {
  const open = vi.fn()
  render(<ArtistNames libraryId={1} name={name} itemKey={1} parts={parts} onOpen={open} />)
  fireEvent.click(screen.getByRole('button', { name: 'Snoop Dogg' }))
  expect(open).toHaveBeenCalledWith(3)
})

it('is one link, or plain words, without the pieces', () => {
  const { rerender } = render(<ArtistNames libraryId={1} name={name} itemKey={1} />, { wrapper: MemoryRouter })
  expect(screen.getByRole('link', { name })).toHaveAttribute('href', '/library/artists/1')
  rerender(<ArtistNames libraryId={1} name={name} />)
  expect(screen.queryByRole('link')).toBeNull()
  expect(screen.getByText(name)).toBeInTheDocument()
})
