import { afterEach, expect, it } from 'vitest'
import { closeNowPlaying, openNowPlaying, useNowPlayingView } from './nowPlaying'
import { renderHook } from '@testing-library/react'

afterEach(() => {
  closeNowPlaying()
  document.body.innerHTML = ''
})

it('opened by a key (O), it grows from the cover in the bar or the mini player, as a click on it does', () => {
  const cover = document.createElement('div')
  cover.dataset.npCover = ''
  cover.getBoundingClientRect = () => ({
    left: 10,
    top: 830,
    width: 56,
    height: 56,
    right: 66,
    bottom: 886,
    x: 10,
    y: 830,
    toJSON: () => ({}),
  })
  document.body.append(cover)
  const view = renderHook(() => useNowPlayingView())
  openNowPlaying()
  view.rerender()
  expect(view.result.current).toMatchObject({ open: true, from: { left: 10, top: 830, width: 56 } })
})
