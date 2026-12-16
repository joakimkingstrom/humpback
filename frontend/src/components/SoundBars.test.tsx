import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { heights, rise } from '../player/levels'
import { soundBars } from '../player/soundCurve'
import { SeekBar } from './controls'
import { BarCurve } from './NowPlayingBar'

afterEach(cleanup)

const LEVELS = Array.from({ length: 200 }, (_, i) => -30 + (i % 20))

it('keeps the plain loudness curve without the track’s dials', () => {
  render(<SeekBar label="Position" seconds={30} length={120} levels={LEVELS} onSeek={() => {}} />)
  expect(screen.getByTestId('seek-curve').querySelectorAll('path')).toHaveLength(2)
  expect(screen.queryByTestId('sound-bars')).toBeNull()
})

it('draws the sound curve’s bars with them: played at full strength, the rest faint, filled smoothly', () => {
  render(<SeekBar label="Position" seconds={30} length={120} levels={LEVELS} sound={{ heavy: '0369', energy: '9630' }} onSeek={() => {}} />)
  const bars = [...screen.getByTestId('sound-bars-played').querySelectorAll('rect')]
  expect(bars).toHaveLength(150)
  expect(screen.getByTestId('seek-curve').querySelectorAll('path')).toHaveLength(0)
  // All of them faint, and again at full strength up to where it's playing (a quarter in):
  // cut there, not bar by bar, so the bar that's playing is part lit.
  expect(screen.getByTestId('sound-bars-to-come').querySelectorAll('rect')).toHaveLength(150)
  expect(screen.getByTestId('sound-bars-to-come')).toHaveAttribute('opacity', '0.38')
  const clip = screen.getByTestId('sound-bars').querySelector('clipPath rect')!
  expect(clip.getAttribute('width')).toBe('250')
  expect(screen.getByTestId('sound-bars-played').getAttribute('clip-path')).toBe(`url(#${clip.parentElement!.id})`)
  // Soft and energetic at the start, heavy and calm at the end.
  expect(Number(bars[10].getAttribute('width'))).toBeLessThan(Number(bars[140].getAttribute('width')))
  expect(bars[10].style.fill).not.toBe(bars[140].style.fill)
})

it('draws them along the bar’s top edge too, in place of its plain curve', () => {
  const curve = rise(heights(LEVELS), 1000)!
  const { rerender } = render(<BarCurve curve={curve} done={0.25} hot />)
  expect(screen.getByTestId('bar-curve').querySelectorAll('path')).toHaveLength(2)
  rerender(<BarCurve curve={curve} bars={soundBars(LEVELS, { energy: '0369' })} done={0.25} hot />)
  expect(screen.getByTestId('bar-curve').querySelectorAll('path')).toHaveLength(0)
  const bars = [...screen.getByTestId('sound-bars-played').querySelectorAll('rect')]
  expect(bars).toHaveLength(150)
  // (Rising from the edge, not mirrored: a bar is as tall as it's loud.)
  expect(Number(bars[10].getAttribute('y')) + Number(bars[10].getAttribute('height'))).toBeCloseTo(1)
})
