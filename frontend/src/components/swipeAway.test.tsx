import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useSwipeAway, type Upright } from './swipeAway'

afterEach(cleanup)

function Row({ onAway, upright, onClick }: { onAway: () => void; upright: Upright; onClick: () => void }) {
  const swipe = useSwipeAway<HTMLDivElement>(onAway, true, upright)
  return (
    <div ref={swipe.ref} {...swipe.handlers} data-testid="row">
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
