import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useDragOrder } from './dragOrder'

afterEach(cleanup)

function Row({ onReorder, onPlay }: { onReorder?: (order: string[]) => void; onPlay?: (key: string) => void }) {
  const [order, setOrder] = useState(['a', 'b', 'c'])
  const drag = useDragOrder(order, (next) => {
    setOrder(next)
    onReorder?.(next)
  })
  return (
    <ul {...drag.list}>
      {drag.shown.map((key) => (
        <li key={key} {...drag.item(key)}>
          <button type="button" onClick={() => onPlay?.(key)}>
            {key}
          </button>
        </li>
      ))}
    </ul>
  )
}

const names = () => screen.getAllByRole('button').map((b) => b.textContent)

describe('useDragOrder', () => {
  it('moves one a place with Alt and an arrow, and keeps it focused', () => {
    const onReorder = vi.fn()
    render(<Row onReorder={onReorder} />)
    const b = screen.getByRole('button', { name: 'b' })
    b.focus()
    fireEvent.keyDown(b, { key: 'ArrowRight', altKey: true })
    expect(names()).toEqual(['a', 'c', 'b'])
    expect(onReorder).toHaveBeenLastCalledWith(['a', 'c', 'b'])
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'b' }))
    // Not past either end; an arrow alone does nothing.
    fireEvent.keyDown(screen.getByRole('button', { name: 'b' }), { key: 'ArrowRight', altKey: true })
    fireEvent.keyDown(screen.getByRole('button', { name: 'a' }), { key: 'ArrowRight' })
    expect(names()).toEqual(['a', 'c', 'b'])
    expect(onReorder).toHaveBeenCalledTimes(1)
  })

  it('leaves a plain click alone', () => {
    const onPlay = vi.fn()
    const onReorder = vi.fn()
    render(<Row onPlay={onPlay} onReorder={onReorder} />)
    const a = screen.getByRole('button', { name: 'a' })
    fireEvent.pointerDown(a, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
    fireEvent.pointerMove(a, { pointerId: 1, clientX: 12, clientY: 11 })
    fireEvent.pointerUp(a, { pointerId: 1, clientX: 12, clientY: 11 })
    fireEvent.click(a)
    expect(onPlay).toHaveBeenCalledWith('a')
    expect(onReorder).not.toHaveBeenCalled()
  })

  it('a drag with the mouse: lifted, and its click after letting go swallowed', () => {
    const onPlay = vi.fn()
    render(<Row onPlay={onPlay} />)
    const a = screen.getByRole('button', { name: 'a' })
    fireEvent.pointerDown(a, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
    fireEvent.pointerMove(a, { pointerId: 1, clientX: 60, clientY: 10 })
    expect(a.closest('li')).toHaveAttribute('data-dragged')
    expect(document.documentElement).toHaveAttribute('data-dragging')
    fireEvent.pointerUp(a, { pointerId: 1, clientX: 60, clientY: 10 })
    fireEvent.click(a)
    expect(onPlay).not.toHaveBeenCalled()
    expect(a.closest('li')).not.toHaveAttribute('data-dragged')
    expect(document.documentElement).not.toHaveAttribute('data-dragging')
  })

  it('Escape puts it back', () => {
    const onReorder = vi.fn()
    render(<Row onReorder={onReorder} />)
    const a = screen.getByRole('button', { name: 'a' })
    fireEvent.pointerDown(a, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
    fireEvent.pointerMove(a, { pointerId: 1, clientX: 60, clientY: 10 })
    fireEvent.keyDown(a, { key: 'Escape' })
    expect(a.closest('li')).not.toHaveAttribute('data-dragged')
    expect(onReorder).not.toHaveBeenCalled()
  })
})
