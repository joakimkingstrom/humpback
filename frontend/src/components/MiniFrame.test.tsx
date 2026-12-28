import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { MiniLook } from '../player/native'
import { MiniFrame } from './MiniFrame'

afterEach(() => {
  cleanup()
  delete (window as { humpback?: unknown }).humpback
})

const shown = () => render(<MiniFrame large={false}>{(over) => <p>{over ? 'over' : 'away'}</p>}</MiniFrame>)

it('has no buttons of its own in a browser', () => {
  shown()
  expect(screen.getByText('away')).toBeInTheDocument()
  expect(screen.queryByRole('button')).toBeNull()
})

it('closes, stays on top, and gets its frame back in the desktop app', () => {
  let look: (now: MiniLook) => void = () => undefined
  let pointer: (over: boolean) => void = () => undefined
  const mini = {
    onLook: (l: typeof look) => ((look = l), () => undefined),
    onPointer: (l: typeof pointer) => ((pointer = l), () => undefined),
    setLook: vi.fn(),
    showApp: vi.fn(),
  }
  const closeMini = vi.fn()
  Object.assign(window, { humpback: { native: { version: 9, mini, closeMini } } })
  shown()
  act(() => look({ frame: false, onTop: true }))
  expect(document.documentElement).toHaveClass('mini-bare')
  act(() => pointer(true))
  expect(screen.getByText('over')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Stay on top', pressed: true }))
  expect(mini.setLook).toHaveBeenLastCalledWith({ onTop: false })
  fireEvent.click(screen.getByRole('button', { name: 'The window’s frame', pressed: false }))
  expect(mini.setLook).toHaveBeenLastCalledWith({ frame: true })
  fireEvent.click(screen.getByRole('button', { name: 'Open the app' }))
  expect(mini.showApp).toHaveBeenCalledOnce()
  fireEvent.click(screen.getByRole('button', { name: 'Close' }))
  expect(closeMini).toHaveBeenCalledOnce()
  // With the system's frame, that has the close button, and moves the window.
  act(() => look({ frame: true, onTop: false }))
  expect(screen.queryByRole('button', { name: 'Close' })).toBeNull()
  expect(document.documentElement).not.toHaveClass('mini-bare')
})
