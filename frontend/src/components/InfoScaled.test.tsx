import { cleanup, render } from '@testing-library/react'
import { useLayoutEffect, useRef } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { InfoScaled } from './NowPlaying'

beforeEach(() => {
  // (jsdom lays nothing out: the track info is 400×300 at its own size.)
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(400)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(300)
})
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it('has its scaled size by the time the view measures where the cover goes', () => {
  let seen = ''
  function View() {
    const box = useRef<HTMLDivElement>(null)
    // As the cover's flight in does: measures in the same moment the view first lays out.
    useLayoutEffect(() => {
      seen = `${box.current!.style.width} × ${box.current!.style.height}`
    }, [])
    return (
      <InfoScaled scale={1.5} box={box}>
        <p>Reversal</p>
      </InfoScaled>
    )
  }
  render(<View />)
  expect(seen).toBe('600px × 450px')
})

it('follows the scale (the panel opening)', () => {
  function View({ scale }: { scale: number }) {
    const box = useRef<HTMLDivElement>(null)
    return (
      <InfoScaled scale={scale} box={box}>
        <p>Reversal</p>
      </InfoScaled>
    )
  }
  const { container, rerender } = render(<View scale={1.25} />)
  const box = container.firstElementChild as HTMLElement
  expect(box.style.width).toBe('500px')
  rerender(<View scale={1} />)
  expect(box.style.width).toBe('400px')
  expect(box.style.height).toBe('300px')
})
