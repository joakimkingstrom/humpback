import { describe, expect, it } from 'vitest'
import { deviceHeader, deviceName, plainHost } from './device'

describe('deviceName', () => {
  it('is a Mac’s own name', async () => {
    const ask = async () => 'Studio Mac\n'
    await expect(deviceName('darwin', ask, () => 'studio-mac.local')).resolves.toBe('Studio Mac')
  })
  it('is the host name elsewhere, or when the Mac gives none', async () => {
    const fails = async () => {
      throw new Error('no scutil')
    }
    await expect(deviceName('darwin', fails, () => 'studio-mac.local')).resolves.toBe('studio-mac')
    await expect(deviceName('win32', fails, () => 'DESKTOP-4F2K')).resolves.toBe('DESKTOP-4F2K')
    await expect(deviceName('linux', fails, () => ' ')).resolves.toBeNull()
  })
})

describe('the header', () => {
  it('carries any name as plain ASCII', () => {
    expect(deviceHeader('Sam’s MacBook')).toBe('Sam%E2%80%99s%20MacBook')
    expect(plainHost('nas.local.')).toBe('nas')
  })
})
