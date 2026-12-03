import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { FlagBackdrop, FlagIcon } from './Flag'

afterEach(cleanup)

it('draws a country’s flag (not an emoji), beside a name and across a panel’s foot', async () => {
  render(
    <>
      <FlagIcon code="SE" />
      <FlagBackdrop code="se" />
    </>,
  )
  const icon = await screen.findByRole('img', { name: 'From Sweden' })
  expect(icon.getAttribute('src')).toMatch(/svg/)
  expect((await screen.findByTestId('flag-backdrop')).style.backgroundImage).toMatch(/svg/)
})

it('draws nothing for a country it has no flag for', () => {
  const { container } = render(
    <>
      <FlagIcon code="XX" />
      <FlagBackdrop code={null} />
    </>,
  )
  expect(container).toBeEmptyDOMElement()
})
