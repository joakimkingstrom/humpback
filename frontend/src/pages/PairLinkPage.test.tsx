import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router'
import { PairLinkPage } from './PairLinkPage'

afterEach(cleanup)

it('says what a pairing link is for, and copies it', async () => {
  window.history.pushState({}, '', '/pair/abcdefghijklmnopqrstuv.0123456789abcdef0123456789abcdef?x=1')
  const writeText = vi.fn(async () => undefined)
  Object.assign(navigator, { clipboard: { writeText } })
  render(
    <MemoryRouter>
      <PairLinkPage />
    </MemoryRouter>,
  )
  expect(screen.getByText('This is a link for pairing two Humpback servers.')).toBeInTheDocument()
  expect(screen.getByText(/Pair with another Humpback/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Copy' }))
  expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/pair/abcdefghijklmnopqrstuv.0123456789abcdef0123456789abcdef`)
  expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
})
