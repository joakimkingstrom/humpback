import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { SeekBar } from './controls'

afterEach(cleanup)

const LEVELS = Array.from({ length: 200 }, (_, i) => -30 + (i % 20))

it('keeps the plain loudness curve without the track’s dials', () => {
  render(<SeekBar label="Position" seconds={30} length={120} levels={LEVELS} onSeek={() => {}} />)
  expect(screen.getByTestId('seek-curve').querySelectorAll('path')).toHaveLength(2)
  expect(screen.queryByTestId('sound-bars')).toBeNull()
})

it('draws the sound curve’s bars with them: played at full strength, the rest faint', () => {
  render(<SeekBar label="Position" seconds={30} length={120} levels={LEVELS} sound={{ heavy: '0369', energy: '9630' }} onSeek={() => {}} />)
  const bars = [...screen.getByTestId('sound-bars').querySelectorAll('rect')]
  expect(bars).toHaveLength(150)
  expect(screen.getByTestId('seek-curve').querySelectorAll('path')).toHaveLength(0)
  expect(bars[10].style.opacity).toBe('1') // (a quarter played)
  expect(bars[100].style.opacity).toBe('0.38')
  // Soft and energetic at the start, heavy and calm at the end.
  expect(Number(bars[10].getAttribute('width'))).toBeLessThan(Number(bars[140].getAttribute('width')))
  expect(bars[10].style.fill).not.toBe(bars[140].style.fill)
})
