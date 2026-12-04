import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { TvWindowButton } from './TvWindowButton'
import { isMac } from '../player/tv'

const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15'
let opened: ReturnType<typeof vi.fn>

beforeEach(() => {
  localStorage.clear()
  opened = vi.fn()
  vi.stubGlobal('open', opened)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('knows a Mac from an iPad', () => {
  expect(isMac(MAC, 0)).toBe(true)
  expect(isMac(MAC, 5)).toBe(false)
  expect(isMac('Mozilla/5.0 (Windows NT 10.0; Win64; x64)', 0)).toBe(false)
})

it('opens the TV window at once, except on a Mac the first time: then it says how first', () => {
  vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(MAC)
  render(<TvWindowButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Show it in a TV window' }))
  expect(opened).not.toHaveBeenCalled()
  expect(screen.getByRole('dialog', { name: 'Showing it on a TV' })).toHaveTextContent('Use as separate display')
  fireEvent.click(screen.getByRole('button', { name: 'Open the TV window' }))
  expect(opened).toHaveBeenCalledWith('/tv', 'plekstender-tv', expect.any(String))
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  // After that, at once; the "?" says it again.
  fireEvent.click(screen.getByRole('button', { name: 'Show it in a TV window' }))
  expect(opened).toHaveBeenCalledTimes(2)
  fireEvent.click(screen.getByRole('button', { name: 'How to show it on a TV with AirPlay' }))
  expect(screen.getByRole('dialog', { name: 'Showing it on a TV' })).toBeInTheDocument()
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
})

it('has no AirPlay help elsewhere', () => {
  vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue('Mozilla/5.0 (Windows NT 10.0; Win64; x64)')
  render(<TvWindowButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Show it in a TV window' }))
  expect(opened).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('button', { name: /AirPlay/ })).not.toBeInTheDocument()
})
