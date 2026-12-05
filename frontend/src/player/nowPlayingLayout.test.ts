import { expect, it } from 'vitest'
import { nowPlayingLayout } from './nowPlayingLayout'

it('has the sizes as tuned on a 1920×1243 window', () => {
  const l = nowPlayingLayout(1920, 1243, 0)
  expect(l.cover).toBeCloseTo(807.95)
  expect(l.gap).toBeCloseTo(72)
  expect(l.info).toBeCloseTo(1.25)
})

it('keeps the track info and the gap in proportion to the cover on any window', () => {
  const tuned = nowPlayingLayout(1920, 1243, 0)
  for (const [w, h] of [
    [1280, 800],
    [1440, 900],
    [2560, 1440],
  ]) {
    const l = nowPlayingLayout(w, h, 0)
    expect(l.info / l.cover).toBeCloseTo(tuned.info / tuned.cover, 6)
    expect(l.gap / l.cover).toBeCloseTo(tuned.gap / tuned.cover, 6)
  }
  // (A wide, short window: the height decides; a tall, narrow one: the width.)
  expect(nowPlayingLayout(2560, 1000, 0).cover).toBeCloseTo(650)
  expect(nowPlayingLayout(1000, 1400, 0).cover).toBeCloseTo(440)
})

it('shrinks everything to the share of the width left beside the panel', () => {
  const shut = nowPlayingLayout(1920, 1243, 0)
  const open = nowPlayingLayout(1920, 1243, 384)
  for (const k of ['cover', 'gap', 'info'] as const) expect(open[k] / shut[k]).toBeCloseTo(0.8)
})

it('keeps the track info readable on a small window, and the cover at least 160px', () => {
  const l = nowPlayingLayout(900, 600, 600)
  expect(l.info).toBe(0.8)
  expect(l.cover).toBe(160)
})
