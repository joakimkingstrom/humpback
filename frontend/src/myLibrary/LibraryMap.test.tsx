import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { LibraryMap } from './LibraryMap'
import { Sky, type SkyArtist } from './sky'

it('says whether the artist pointed at is in the library', () => {
  const artist = (key: number, name: string): SkyArtist => ({ key, name, genre: 'rock', style: 'Prog Rock', x: 0, y: 0, known: false })
  const [one, two] = [artist(1, 'One'), artist(2, 'Two')]
  const near = vi.spyOn(Sky.prototype, 'near').mockReturnValue(one)
  const shown = { inside: new Map([[1, 0]]), chosen: [], leftOut: [], alike: [] }
  const { container } = render(<LibraryMap artists={[one, two]} shown={shown} />)
  const canvas = container.querySelector('canvas')!
  fireEvent.pointerMove(canvas)
  expect(screen.getByText('One · Prog Rock')).toBeInTheDocument()
  expect(screen.getByText('In my library')).toHaveClass('text-ok')
  near.mockReturnValue(two)
  fireEvent.pointerMove(canvas)
  expect(screen.getByText('Not in my library')).toHaveClass('text-danger')
  near.mockRestore()
})
