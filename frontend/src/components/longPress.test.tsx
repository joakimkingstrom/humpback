import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { HOLD_MS, nextTip, useLongPress } from './longPress'

beforeEach(() => vi.useFakeTimers())
afterEach(() => {
  cleanup()
  vi.useRealTimers()
})

function Next({ onClick, onHold }: { onClick: () => void; onHold: () => void }) {
  return (
    <button type="button" {...useLongPress(onClick, onHold)}>
      Next
    </button>
  )
}

it('tells a click from a long press (whose own click is not a click too)', () => {
  const click = vi.fn()
  const hold = vi.fn()
  render(<Next onClick={click} onHold={hold} />)
  const b = screen.getByRole('button')
  fireEvent.pointerDown(b, { button: 0 })
  fireEvent.pointerUp(b)
  fireEvent.click(b)
  expect([click.mock.calls.length, hold.mock.calls.length]).toEqual([1, 0])
  fireEvent.pointerDown(b, { button: 0 })
  act(() => vi.advanceTimersByTime(HOLD_MS + 10))
  fireEvent.pointerUp(b)
  fireEvent.click(b)
  expect([click.mock.calls.length, hold.mock.calls.length]).toEqual([1, 1])
})

it("says what a long press does, when it's not what a click does", () => {
  expect(nextTip({ skip_fade: false, hold_fade: true })).toBe('Next (hold it to fade into the next track)')
  expect(nextTip({ skip_fade: true, hold_fade: false })).toBe('Next (hold it to skip at once)')
  expect(nextTip({ skip_fade: true, hold_fade: true })).toBe('Next')
})
