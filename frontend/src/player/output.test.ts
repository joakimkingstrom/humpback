import { afterEach, expect, it, vi } from 'vitest'
import { currentOutput, setOutput } from './equaliser'
import { followOutput, outputName } from './output'

const out = (deviceId: string, label: string) => ({ kind: 'audiooutput', deviceId, label })

afterEach(() => setOutput(null))

it('names the default output, as the browser gives it', () => {
  expect(
    outputName([
      { kind: 'audioinput', deviceId: 'default', label: 'Default - Mic' },
      out('default', 'Default - AirPods Pro'),
      out('a1', 'AirPods Pro'),
    ]),
  ).toBe('AirPods Pro')
  expect(outputName([out('default', 'Default - Speakers (Realtek(R) Audio)')])).toBe('Speakers (Realtek(R) Audio)')
  expect(outputName([out('only', 'USB DAC')])).toBe('USB DAC')
})

it('has no name where the browser gives none', () => {
  // (A browser before the microphone's allowed, Linux's plain "Default", Firefox's empty list.)
  expect(outputName([out('default', ''), out('a1', '')])).toBeNull()
  expect(outputName([out('default', 'Default')])).toBeNull()
  expect(outputName([])).toBeNull()
  expect(outputName([out('a1', 'One'), out('a2', 'Two')])).toBeNull()
})

it('follows the output as devices come and go', async () => {
  let devices = [out('default', 'Default - Speakers')]
  const listeners: (() => void)[] = []
  vi.stubGlobal('navigator', {
    mediaDevices: {
      enumerateDevices: () => Promise.resolve(devices),
      addEventListener: (_: string, l: () => void) => listeners.push(l),
      removeEventListener: vi.fn(),
    },
  })
  const stop = followOutput()
  await vi.waitFor(() => expect(currentOutput()).toBe('Speakers'))
  devices = [out('default', 'Default - Headphones'), out('a', 'Headphones'), out('b', 'Speakers')]
  listeners.forEach((l) => l())
  await vi.waitFor(() => expect(currentOutput()).toBe('Headphones'))
  stop()
  vi.unstubAllGlobals()
})
