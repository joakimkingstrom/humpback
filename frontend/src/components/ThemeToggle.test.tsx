import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ThemeChoice } from '../theme'
import { ThemeToggle } from './ThemeToggle'

function Harness({ first, chosen }: { first: ThemeChoice; chosen: ThemeChoice[] }) {
  const [choice, setChoice] = useState(first)
  return (
    <ThemeToggle
      choice={choice}
      onChoose={(next) => {
        chosen.push(next)
        setChoice(next)
      }}
    />
  )
}

/** The buttons someone can see and reach, by their words. */
const reachable = () =>
  screen
    .getAllByRole('button', { hidden: true })
    .filter((b) => b.getAttribute('tabindex') !== '-1' && !b.hasAttribute('aria-hidden'))
    .map((b) => b.textContent)

describe('the theme toggle', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('switches to Dark at once and opens Black below it; Black then folds into its place', () => {
    const chosen: ThemeChoice[] = []
    render(<Harness first="light" chosen={chosen} />)
    expect(reachable()).toEqual(['Light', 'Dark', 'System'])
    fireEvent.click(screen.getByRole('button', { name: 'Dark' }))
    expect(chosen).toEqual(['dark'])
    expect(reachable()).toEqual(['Light', 'Dark', 'Black', 'System'])
    fireEvent.click(screen.getByRole('button', { name: 'Black' }))
    expect(chosen).toEqual(['dark', 'black'])
    act(() => vi.advanceTimersByTime(1000))
    // Folded: the side says Black, and Dark is gone from it.
    expect(reachable()).toEqual(['Light', 'Black', 'System'])
    expect(screen.getByRole('button', { name: 'Black' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('opens again from Black without changing the theme, and goes back to Light in one click', () => {
    const chosen: ThemeChoice[] = []
    render(<Harness first="black" chosen={chosen} />)
    fireEvent.click(screen.getByRole('button', { name: 'Black' }))
    expect(chosen).toEqual([])
    expect(reachable()).toEqual(['Light', 'Dark', 'Black', 'System'])
    fireEvent.click(screen.getByRole('button', { name: 'Light' }))
    expect(chosen).toEqual(['light'])
    expect(reachable()).toEqual(['Light', 'White', 'Dark', 'System'])
  })
})
