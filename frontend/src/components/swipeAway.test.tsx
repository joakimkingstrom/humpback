import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useSwipeAway, type Upright } from './swipeAway'

afterEach(cleanup)

function Row({ onAway, upright, onClick }: { onAway: () => void; upright: Upright; onClick: () => void }) {
  const swipe = useSwipeAway<HTMLDivElement>(onAway, true, upright)
  return (
    <div
      ref={swipe.ref}
      {...swipe.handlers}
      data-testid="row"
      style={swipe.offset ? { transform: `translateX(${swipe.offset}px)` } : undefined}
    >
      <button type="button" onClick={() => !swipe.swiped() && onClick()}>
        Airbag
      </button>
    </div>
  )
}

const upright = () => ({ start: vi.fn(), move: vi.fn(), drop: vi.fn(), cancel: vi.fn() })

it('moves a row dragged up or down with the mouse (anywhere on it), and that is not a click', () => {
  const up = upright()
  const onClick = vi.fn()
  render(<Row onAway={vi.fn()} upright={up} onClick={onClick} />)
  const row = screen.getByTestId('row')
  fireEvent.pointerDown(row, { button: 0, clientX: 50, clientY: 100, pointerId: 1, pointerType: 'mouse' })
  fireEvent.pointerMove(row, { clientX: 52, clientY: 104, pointerId: 1, pointerType: 'mouse' }) // (not yet)
  expect(up.start).not.toHaveBeenCalled()
  fireEvent.pointerMove(row, { clientX: 53, clientY: 140, pointerId: 1, pointerType: 'mouse' })
  expect(up.start).toHaveBeenCalledOnce()
  expect(up.move).toHaveBeenLastCalledWith(row, 140)
  fireEvent.pointerUp(row, { clientX: 53, clientY: 140, pointerId: 1, pointerType: 'mouse' })
  expect(up.drop).toHaveBeenCalledOnce()
  fireEvent.click(screen.getByRole('button', { name: 'Airbag' }))
  expect(onClick).not.toHaveBeenCalled()
  // A click is still a click.
  fireEvent.click(screen.getByRole('button', { name: 'Airbag' }))
  expect(onClick).toHaveBeenCalledOnce()
})

it('leaves a finger going up or down to scroll the list', () => {
  const up = upright()
  render(<Row onAway={vi.fn()} upright={up} onClick={vi.fn()} />)
  const row = screen.getByTestId('row')
  fireEvent.pointerDown(row, { button: 0, clientX: 50, clientY: 100, pointerId: 2, pointerType: 'touch' })
  fireEvent.pointerMove(row, { clientX: 50, clientY: 160, pointerId: 2, pointerType: 'touch' })
  fireEvent.pointerUp(row, { clientX: 50, clientY: 160, pointerId: 2, pointerType: 'touch' })
  expect(up.start).not.toHaveBeenCalled()
  expect(up.drop).not.toHaveBeenCalled()
})

const finger = (x: number, y: number) => {
  const touch = { identifier: 7, clientX: x, clientY: y }
  return { touches: [touch], changedTouches: [touch] }
}

it('takes a row away when a finger swipes it right, though its pointer was cancelled (an iPad, in a list that scrolls)', () => {
  const onAway = vi.fn()
  const onClick = vi.fn()
  render(<Row onAway={onAway} upright={upright()} onClick={onClick} />)
  const row = screen.getByTestId('row')
  Object.defineProperty(row, 'offsetWidth', { value: 300 })
  // What an iPad sends: the pointer goes down, and is cancelled as the finger starts to move;
  // the touch events carry on.
  fireEvent.pointerDown(row, { button: 0, clientX: 20, clientY: 100, pointerId: 3, pointerType: 'touch' })
  fireEvent.touchStart(row, finger(20, 100))
  fireEvent.touchMove(row, finger(26, 101)) // (not yet)
  expect(row.style.transform).toBe('')
  fireEvent.pointerCancel(row, { pointerId: 3, pointerType: 'touch' })
  const moved = fireEvent.touchMove(row, finger(80, 104))
  expect(moved).toBe(false) // (kept from scrolling the list)
  expect(row.style.transform).toBe('translateX(60px)')
  fireEvent.pointerCancel(row, { pointerId: 3, pointerType: 'touch' })
  expect(row.style.transform).toBe('translateX(60px)') // (still in hand)
  fireEvent.touchMove(row, finger(190, 106))
  fireEvent.touchEnd(row, { touches: [], changedTouches: [{ identifier: 7, clientX: 190, clientY: 106 }] })
  expect(onAway).toHaveBeenCalledOnce()
  // The tap that may follow isn't a click on it.
  fireEvent.click(screen.getByRole('button', { name: 'Airbag' }))
  expect(onClick).not.toHaveBeenCalled()
})

it('lets a finger scroll the list, and lets a short swipe go back', () => {
  const onAway = vi.fn()
  render(<Row onAway={onAway} upright={upright()} onClick={vi.fn()} />)
  const row = screen.getByTestId('row')
  Object.defineProperty(row, 'offsetWidth', { value: 300 })
  fireEvent.touchStart(row, finger(20, 100))
  expect(fireEvent.touchMove(row, finger(24, 150))).toBe(true) // (up and down: the browser's)
  fireEvent.touchMove(row, finger(120, 150))
  expect(row.style.transform).toBe('')
  fireEvent.touchEnd(row, { touches: [], changedTouches: [{ identifier: 7, clientX: 120, clientY: 150 }] })
  // A short one slides back.
  fireEvent.touchStart(row, finger(20, 100))
  fireEvent.touchMove(row, finger(70, 100))
  expect(row.style.transform).toBe('translateX(50px)')
  fireEvent.touchEnd(row, { touches: [], changedTouches: [{ identifier: 7, clientX: 70, clientY: 100 }] })
  expect(row.style.transform).toBe('')
  expect(onAway).not.toHaveBeenCalled()
})
