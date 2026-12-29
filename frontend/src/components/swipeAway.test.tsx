import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { decides, gliding, liftedAtSpeed, newTrack, note, useSwipeAway, wheelPixels, type Step, type Upright } from './swipeAway'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function Row({ onAway, upright, onClick }: { onAway: () => void; upright: Upright; onClick: () => void }) {
  const swipe = useSwipeAway<HTMLDivElement, HTMLDivElement>({ right: onAway }, { upright })
  return (
    <div ref={swipe.slot} style={swipe.slotStyle} data-testid="slot">
      <div ref={swipe.ref} {...swipe.handlers} data-testid="row" style={swipe.rowStyle}>
        <button type="button" onClick={() => !swipe.swiped() && onClick()}>
          Airbag
        </button>
      </div>
    </div>
  )
}

const upright = () => ({ start: vi.fn(), move: vi.fn(), drop: vi.fn(), cancel: vi.fn() })

/** The clock the swipe reads, moved by hand. */
function clock() {
  let now = 1000
  vi.spyOn(performance, 'now').mockImplementation(() => now)
  return (ms: number) => (now += ms)
}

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
const lift = (x: number, y: number) => ({ touches: [], changedTouches: [{ identifier: 7, clientX: x, clientY: y }] })

it('takes a row away when a finger lets go moving right, though its pointer was cancelled (an iPad, in a list that scrolls)', async () => {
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
  fireEvent.touchEnd(row, lift(190, 106))
  // The tap that may follow at once isn't a click on it. (Before any waiting: it only counts as
  // the swipe's for a moment.)
  fireEvent.click(screen.getByRole('button', { name: 'Airbag' }))
  expect(onClick).not.toHaveBeenCalled()
  // Out it slides, the gap closes, and then it's gone.
  expect(row.style.transform).toBe('translateX(320px)')
  expect(onAway).not.toHaveBeenCalled()
  await waitFor(() => expect(onAway).toHaveBeenCalledOnce())
  expect(screen.getByTestId('slot').style.height).toBe('0px')
})

it('puts a row back when a finger stops or turns back before letting go, not for a wobble', () => {
  const tick = clock()
  render(<Row onAway={vi.fn()} upright={upright()} onClick={vi.fn()} />)
  const row = screen.getByTestId('row')
  Object.defineProperty(row, 'offsetWidth', { value: 300 })
  // Up and down: the browser's (the list scrolls).
  fireEvent.touchStart(row, finger(20, 100))
  expect(fireEvent.touchMove(row, finger(24, 150))).toBe(true)
  fireEvent.touchMove(row, finger(120, 150))
  expect(row.style.transform).toBe('')
  fireEvent.touchEnd(row, lift(120, 150))
  // Far, then held still a while: back.
  fireEvent.touchStart(row, finger(20, 100))
  fireEvent.touchMove(row, finger(80, 100))
  fireEvent.touchMove(row, finger(150, 100))
  tick(300)
  fireEvent.touchEnd(row, lift(150, 100))
  expect(row.style.transform).toBe('')
  // Far, then turning back a little: back.
  fireEvent.touchStart(row, finger(20, 100))
  fireEvent.touchMove(row, finger(150, 100))
  tick(16)
  fireEvent.touchMove(row, finger(142, 100))
  fireEvent.touchEnd(row, lift(142, 100))
  expect(row.style.transform).toBe('')
  // A finger's wobble as it lifts (under 4 px) isn't turning back: it goes.
  fireEvent.touchStart(row, finger(20, 100))
  fireEvent.touchMove(row, finger(150, 100))
  tick(16)
  fireEvent.touchMove(row, finger(148, 100))
  fireEvent.touchEnd(row, lift(148, 100))
  expect(row.style.transform).toBe('translateX(320px)')
})

it('lets a short swipe go back, however it ends', () => {
  render(<Row onAway={vi.fn()} upright={upright()} onClick={vi.fn()} />)
  const row = screen.getByTestId('row')
  fireEvent.touchStart(row, finger(20, 100))
  fireEvent.touchMove(row, finger(50, 100))
  expect(row.style.transform).toBe('translateX(30px)')
  fireEvent.touchEnd(row, lift(55, 100))
  expect(row.style.transform).toBe('')
})

describe('a trackpad', () => {
  /** A swipe's steps (px, as the wheel's deltaX), every `gap` ms. */
  const steps = (ds: number[], gap = 16.7): Step[] => ds.map((d, i) => ({ t: i * gap, d }))
  // From a Safari log, 19 Dec: speeding up to 17 px a step, then slowing down, fingers still on.
  const slowedDown = steps([2, 3, 6, 8, 9, 15, 14, 14, 17, 12, 13, 12, 10, 7, 6, 4, 2, 1, 1, 1])
  // Lifted at full speed: the glide starts at the fastest.
  const flicked = steps([2, 5, 10, 15, 17, 17, 16, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1])
  // The same, from a screen that sends steps twice as often, each half the size.
  const flicked120 = steps(
    flicked.flatMap((s) => [s.d / 2, s.d / 2]),
    8.35,
  )

  it('tells a glide (fingers lifted while moving) from slowing down', () => {
    expect(gliding(flicked)).toBe(true)
    expect(liftedAtSpeed(flicked)).toBe(true)
    expect(liftedAtSpeed(slowedDown)).toBe(false)
  })

  it('goes by speed, not step size, so a faster screen is the same', () => {
    expect(gliding(flicked120)).toBe(true)
    expect(liftedAtSpeed(flicked120)).toBe(true)
  })

  it('needs a glide to shrink for a while, from a quick enough start', () => {
    expect(gliding(steps([20, 18, 16]))).toBe(false) // (too short to tell)
    expect(gliding(steps([3, 3, 3, 2, 2, 2, 2, 1, 1, 1, 1, 1]))).toBe(false) // (a slow swipe)
  })

  it('counts lines and pages as pixels', () => {
    expect(wheelPixels({ deltaX: -3, deltaY: 1, deltaMode: 1 }, 800)).toEqual([-48, 16])
    expect(wheelPixels({ deltaX: 1, deltaY: 0, deltaMode: 2 }, 800)).toEqual([800, 0])
    expect(wheelPixels({ deltaX: -7, deltaY: 0, deltaMode: 0 }, 800)).toEqual([-7, 0])
  })

  it('decides by the glide; without one, by a line only where glides are never seen', () => {
    const track = newTrack()
    ;[0, 30, 60, 90, 110].forEach((x, i) => note(track, i * 16, x))
    expect(decides(110, track, { by: 'glide' })).toBe(true)
    expect(decides(110, track, { by: 'trackpad', line: null })).toBe(false) // (stopped first)
    expect(decides(110, track, { by: 'trackpad', line: 105 })).toBe(true)
    expect(decides(30, track, { by: 'glide' })).toBe(false) // (under 40 px)
  })
})
