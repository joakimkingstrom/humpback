import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { FlagArea, FlagBackdrop, FlagIcon } from './Flag'

afterEach(cleanup)

it('draws a country’s flag (not an emoji), beside a name and across a panel’s foot (pinned there, above what covers it)', async () => {
  render(
    <>
      <FlagIcon code="SE" />
      <FlagArea foot="76px">
        <FlagBackdrop code="se" />
      </FlagArea>
    </>,
  )
  const icon = await screen.findByRole('img', { name: 'From Sweden' })
  expect(icon.getAttribute('src')).toMatch(/svg/)
  const flag = await screen.findByTestId('flag-backdrop')
  expect(flag.style.backgroundImage).toMatch(/svg/)
  expect((flag.parentElement as HTMLElement).style.bottom).toBe('76px')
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
