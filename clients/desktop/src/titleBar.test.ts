import { describe, expect, it } from 'vitest'
import { barColoursFrom, buttonsRoom, overlay, plainBar, trafficLights, APP_COLOURS, PLAY_BAR } from './titleBar'

describe('the title bar', () => {
  it('centres macOS’s window buttons in Play’s header, and leaves them be elsewhere', () => {
    expect(trafficLights(true)).toEqual({ x: 20, y: 20 })
    expect(trafficLights(false)).toBeNull()
  })

  it('makes room for the window buttons where each system has them', () => {
    expect(buttonsRoom('darwin')).toEqual({ left: 84, right: 0 })
    expect(buttonsRoom('win32')).toEqual({ left: 0, right: 138 })
    expect(buttonsRoom('linux')).toEqual({ left: 0, right: 138 })
  })

  it('is as tall as Play’s header in Play, and as a usual title bar elsewhere', () => {
    expect(overlay(true, APP_COLOURS, 'win32')).toEqual({ color: '#0b1c2c', symbolColor: '#eaf4f4', height: PLAY_BAR })
    expect(overlay(false, APP_COLOURS, 'linux').height).toBe(32)
    expect(plainBar('darwin')).toBe(28)
  })

  it('takes plain colours only, and nothing see-through', () => {
    expect(barColoursFrom({ background: '#0B1C2C', text: 'rgb(232, 241, 242)' })).toEqual({
      background: '#0B1C2C',
      text: 'rgb(232, 241, 242)',
    })
    expect(barColoursFrom({ background: 'rgba(255, 255, 255, 1)', text: '#000' })).not.toBeNull()
    expect(barColoursFrom({ background: 'rgba(0, 0, 0, 0)', text: '#000' })).toBeNull()
    expect(barColoursFrom({ background: 'rgba(0, 0, 0, 0.5)', text: '#000' })).toBeNull()
    expect(barColoursFrom({ background: 'url(x)', text: '#000' })).toBeNull()
    expect(barColoursFrom({ background: '#fff' })).toBeNull()
    expect(barColoursFrom('#fff')).toBeNull()
    expect(barColoursFrom(null)).toBeNull()
  })
})
