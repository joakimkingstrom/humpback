import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ColorPicker } from './controls'

afterEach(cleanup)

it('picks any colour with the square and the hue, and a swatch in one go', () => {
  const onChange = vi.fn()
  render(<ColorPicker value="#ff0000" label="Text colour" onChange={onChange} />)
  fireEvent.click(screen.getByRole('button', { name: 'Text colour: #ff0000' }))
  // No hex field: a picker of our own.
  expect(screen.queryByRole('textbox')).toBeNull()
  // The hue a step on: from red towards yellow.
  fireEvent.keyDown(screen.getByRole('slider', { name: 'Hue' }), { key: 'ArrowRight' })
  expect(onChange).toHaveBeenLastCalledWith('#ff0d00')
  // Darker in the square.
  fireEvent.keyDown(screen.getByRole('slider', { name: 'Saturation and brightness' }), { key: 'ArrowDown', shiftKey: true })
  expect(onChange).toHaveBeenLastCalledWith('#e60b00')
  // A swatch sets it and closes the picker.
  fireEvent.click(screen.getByRole('button', { name: '#3e63dd' }))
  expect(onChange).toHaveBeenLastCalledWith('#3e63dd')
  expect(screen.queryByRole('dialog')).toBeNull()
})
