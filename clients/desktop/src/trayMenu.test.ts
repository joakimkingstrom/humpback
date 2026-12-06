import { describe, expect, it } from 'vitest'
import { trayMenu } from './trayMenu'

describe('the tray’s menu', () => {
  it('shows what’s playing, the controls for it and its stars', () => {
    const lines = trayMenu(
      { key: '1', title: 'Walk on the Mild Side', artist: 'Satin Tube', album: null, cover: null, playing: true, rating: 8 },
      true,
    )
    expect(lines[0]).toEqual({ kind: 'label', label: 'Walk on the Mild Side · Satin Tube' })
    expect(lines).toContainEqual({ kind: 'command', label: 'Pause', command: { kind: 'play-pause' }, enabled: true })
    expect(lines).toContainEqual({ kind: 'stars', label: 'Rate', current: 8, enabled: true })
  })
  it('has nothing to control with nothing playing', () => {
    const lines = trayMenu(null, true)
    expect(lines[0]).toEqual({ kind: 'label', label: 'Nothing playing' })
    expect(lines.filter((l) => 'enabled' in l && l.enabled)).toEqual([])
  })
  it('offers an update when there is one', () => {
    expect(trayMenu(null, true, 'Restart to update to 0.2.0')).toContainEqual({ kind: 'update', label: 'Restart to update to 0.2.0' })
    expect(trayMenu(null, true).some((l) => l.kind === 'update')).toBe(false)
  })
})
