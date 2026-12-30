import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { placesAt, type CoverMaskOf } from '../api/quiz'
import { CoverMask } from './CoverMask'

afterEach(cleanup)

const mask = (way: CoverMaskOf['way'], amount: number, order: number[] = []): CoverMaskOf => ({ way, amount, order, x: 0.25, y: 0.5 })
const shown = (of: CoverMaskOf | null, left: number) => render(<CoverMask src="/cover.jpg" mask={of} left={left} blur={28} />).container

it('puts the pieces back one at a time, and all of them by the end', () => {
  const order = [3, 0, 1, 2]
  expect(placesAt(order, 0)).toEqual(order)
  for (let done = 0; done <= 4; done++) {
    const places = placesAt(order, done)
    expect([...places].sort()).toEqual([0, 1, 2, 3]) // never two in one place
    expect(places.slice(0, done)).toEqual([0, 1, 2, 3].slice(0, done))
  }
})

it('hides a cover each way, and shows the whole of it at the end', () => {
  const nine = [1, 2, 3, 4, 5, 6, 7, 8, 0]
  expect(shown(mask('tiles', 3, nine), 1).querySelectorAll('span')).toHaveLength(9)
  // Squares: one is lifted from the start, the rest as time goes.
  expect(shown(mask('squares', 3, nine), 1).querySelectorAll('span.opacity-0')).toHaveLength(1)
  expect(shown(mask('squares', 3, nine), 0.5).querySelectorAll('span.opacity-0')).toHaveLength(5)
  expect(shown(mask('zoom', 5), 1).querySelector('img')?.style.transform).toBe('scale(5)')
  expect(shown(mask('hole', 22), 1).querySelector('img')?.style.clipPath).toContain('circle(22% at 25% 50%)')
  expect(shown(mask('blur', 1), 1).querySelector('img')?.style.filter).toBe('blur(28px)')
  expect(shown(null, 0.5).querySelector('img')?.style.filter).toBe('blur(14px)') // (an older server)
  expect(shown(mask('dots', 10), 1).querySelector('canvas')).toBeTruthy()
  cleanup()
  for (const way of ['tiles', 'squares', 'zoom', 'hole', 'blur', 'dots'] as const) {
    shown(mask(way, 3, nine), 0)
    expect(screen.getByRole('img', { name: 'An album cover' }).getAttribute('style')).toBeNull()
    cleanup()
  }
})
