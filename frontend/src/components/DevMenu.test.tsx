import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useDevPart } from '../devOptions'
import { DevMenu } from './DevMenu'

let dev: boolean
const mutate = vi.fn()
vi.mock('../api/hooks', () => ({
  useDevMode: () => dev,
  usePlayerSettings: () => ({ sound_level_panel: false, fades: true }),
  useSetPreferences: () => ({ mutate }),
}))

function Shows() {
  const loudness = useDevPart('loudness')
  const numbers = useDevPart('numbers')
  return <p data-testid="shows">{[loudness && 'loudness', numbers && 'numbers'].filter(Boolean).join(' ')}</p>
}

const show = () =>
  render(
    <MemoryRouter>
      <DevMenu />
      <Shows />
    </MemoryRouter>,
  )

beforeEach(() => {
  dev = true
  localStorage.clear()
  mutate.mockReset()
})
afterEach(cleanup)

it('isn’t in the header without dev mode', () => {
  dev = false
  show()
  expect(screen.queryByRole('button', { name: 'Dev mode' })).toBeNull()
  expect(screen.getByTestId('shows')).toHaveTextContent('')
})

it('turns dev mode’s parts on and off', () => {
  show()
  expect(screen.getByTestId('shows')).toHaveTextContent('loudness numbers')
  fireEvent.click(screen.getByRole('button', { name: 'Dev mode' }))
  const menu = screen.getByRole('dialog', { name: 'Dev mode' })
  // The sound level panel: the setting, kept with the person's others.
  fireEvent.click(within(menu).getByRole('switch', { name: 'Sound level panel' }))
  expect(mutate).toHaveBeenCalledWith({ player: { sound_level_panel: true, fades: true } })
  // The rest: in this browser.
  const loudness = within(menu).getByRole('switch', { name: 'Loudness… in track menus' })
  fireEvent.click(loudness)
  expect(loudness).toHaveAttribute('aria-checked', 'false')
  expect(screen.getByTestId('shows')).toHaveTextContent(/^numbers$/)
  fireEvent.click(within(menu).getByRole('switch', { name: 'The analysis’s numbers' }))
  expect(screen.getByTestId('shows')).toHaveTextContent(/^$/)
  expect(localStorage.getItem('dev-options-off')).toBe('loudness,numbers')
  fireEvent.click(loudness)
  expect(screen.getByTestId('shows')).toHaveTextContent(/^loudness$/)
  expect(within(menu).getByRole('link', { name: 'Between tracks’ advanced settings' })).toHaveAttribute(
    'href',
    '/settings/play/player/fades',
  )
})
