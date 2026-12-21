import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Stars } from './library'
import { fitted, ratingText, ScaleContext, type RatingScale } from './ratingScale'
import { StarRating } from './StarRating'

afterEach(cleanup)

const THUMBS: RatingScale = { scale: 'thumbs', like: 8 }
const WHOLE: RatingScale = { scale: 'whole', like: 6 }

function rate(scale: RatingScale, value: number | null) {
  const onChange = vi.fn()
  render(
    <ScaleContext.Provider value={scale}>
      <StarRating label="Rate Glory Box" value={value} onChange={onChange} />
    </ScaleContext.Provider>,
  )
  return onChange
}

describe('Rating, as the person rates', () => {
  it('likes at the chosen stars, dislikes at one, and clears the one that’s on', () => {
    let onChange = rate(THUMBS, null)
    fireEvent.click(screen.getByRole('button', { name: 'Like' }))
    expect(onChange).toHaveBeenLastCalledWith(8)
    fireEvent.click(screen.getByRole('button', { name: 'Dislike' }))
    expect(onChange).toHaveBeenLastCalledWith(2)
    cleanup()

    // Three stars from before is a like; pressing it again clears it.
    onChange = rate(THUMBS, 6)
    expect(screen.getByRole('button', { name: 'Like' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Dislike' })).toHaveAttribute('aria-pressed', 'false')
    fireEvent.click(screen.getByRole('button', { name: 'Like' }))
    expect(onChange).toHaveBeenLastCalledWith(null)
  })

  it('steps a whole star at a time with whole stars', () => {
    const onChange = rate(WHOLE, 7)
    const stars = screen.getByRole('slider', { name: 'Rate Glory Box' })
    fireEvent.keyDown(stars, { key: 'ArrowRight' })
    expect(onChange).toHaveBeenLastCalledWith(8)
    fireEvent.keyDown(stars, { key: 'ArrowLeft' })
    expect(onChange).toHaveBeenLastCalledWith(6)
    fireEvent.keyDown(stars, { key: '3', shiftKey: true }) // (no halves)
    expect(onChange).toHaveBeenLastCalledWith(6)
  })

  it('shows a rating as a thumb for someone who rates with likes', () => {
    render(
      <ScaleContext.Provider value={THUMBS}>
        <Stars rating={6} />
        <Stars rating={4} />
      </ScaleContext.Provider>,
    )
    expect(screen.getByRole('img', { name: 'Liked' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Disliked' })).toBeInTheDocument()
  })

  it('fits a swipe or a click to the scale, and says it', () => {
    expect([fitted(7, THUMBS), fitted(5, THUMBS), fitted(7, WHOLE), fitted(1, WHOLE)]).toEqual([8, 2, 8, 2])
    expect(fitted(7, { scale: 'half', like: 6 })).toBe(7)
    expect([ratingText(7, THUMBS), ratingText(7, WHOLE)]).toEqual(['Liked', '3½ ★'])
  })
})
