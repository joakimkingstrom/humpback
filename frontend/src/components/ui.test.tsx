import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { Card } from './ui'

afterEach(() => {
  cleanup()
  localStorage.clear()
})

function renderCard() {
  render(
    <Card
      title="Tags in the files"
      collapsible="test-card"
      summary={<span>13 of 13 songs differ from Plex</span>}
      action={<a href="#help">Help</a>}
    >
      <p>The songs</p>
      <button type="button">Fix</button>
    </Card>,
  )
}

it('opens a closed card on a click anywhere on it, and closes from anywhere on its header', () => {
  renderCard()
  const title = screen.getByRole('button', { name: 'Tags in the files' })
  expect(title).toHaveAttribute('aria-expanded', 'false')
  // The summary on the right, not only the title.
  fireEvent.click(screen.getByText('13 of 13 songs differ from Plex'))
  expect(title).toHaveAttribute('aria-expanded', 'true')
  // Clicks in the content, or on a button or link in it, leave it open.
  fireEvent.click(screen.getByText('The songs'))
  fireEvent.click(screen.getByRole('button', { name: 'Fix' }))
  fireEvent.click(screen.getByRole('link', { name: 'Help' }))
  expect(title).toHaveAttribute('aria-expanded', 'true')
  // The header (here, beside the title) closes it.
  fireEvent.click(title.closest('header')!)
  expect(title).toHaveAttribute('aria-expanded', 'false')
  // The title itself toggles once (not twice, with the card's click).
  fireEvent.click(title)
  expect(title).toHaveAttribute('aria-expanded', 'true')
  fireEvent.click(title)
  expect(title).toHaveAttribute('aria-expanded', 'false')
})
