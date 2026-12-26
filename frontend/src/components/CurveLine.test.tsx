import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { CurveLine } from './CurveLine'

afterEach(cleanup)

it('draws a thin line across the middle, in the accent colour, with a shadow above and light below', () => {
  render(<CurveLine />)
  const [shadow, line, light] = [...screen.getByTestId('curve-line').querySelectorAll('rect')]
  for (const part of [shadow, line, light]) {
    expect([part.getAttribute('y'), part.getAttribute('width'), part.getAttribute('height')]).toEqual(['50%', '100%', '0.5'])
  }
  expect(line).toHaveClass('curve-line')
  expect([shadow.getAttribute('fill'), light.getAttribute('fill')]).toEqual(['#000', '#fff'])
})
