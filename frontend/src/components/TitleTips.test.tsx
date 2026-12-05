import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { TitleTips } from './Tooltip'

afterEach(() => vi.useRealTimers())

it("shows a plain title in the app's tooltip, never leaving it for the browser", () => {
  vi.useFakeTimers()
  render(
    <>
      <table>
        <tbody>
          <tr>
            <td title="Artist/Album/01 Track.flac">01 Track.flac</td>
          </tr>
        </tbody>
      </table>
      <button title="Refresh">
        <svg aria-hidden="true" />
      </button>
      <TitleTips />
    </>,
  )
  const cell = screen.getByText('01 Track.flac')
  fireEvent.pointerOver(cell)
  // The browser's is gone at once; ours shows after a moment.
  expect(cell).not.toHaveAttribute('title')
  expect(screen.queryByRole('tooltip')).toBeNull()
  act(() => vi.advanceTimersByTime(300))
  expect(screen.getByRole('tooltip')).toHaveTextContent('Artist/Album/01 Track.flac')
  expect(cell).toHaveAccessibleDescription('Artist/Album/01 Track.flac')
  fireEvent.pointerOut(cell, { relatedTarget: document.body })
  expect(screen.queryByRole('tooltip')).toBeNull()

  // An icon with only a title keeps it as its name; focus shows it straight away.
  const button = screen.getByRole('button', { name: 'Refresh' })
  act(() => button.focus())
  act(() => vi.advanceTimersByTime(0))
  expect(screen.getByRole('tooltip')).toHaveTextContent('Refresh')
  expect(screen.getByRole('button', { name: 'Refresh' })).toBe(button)
})
