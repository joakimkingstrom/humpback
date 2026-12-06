import { setOutput } from './equaliser'

/**
 * Which output the music comes out of: the system's default (Play doesn't pick one), by its
 * name, for the equaliser to keep one per output.
 *
 * The name is only there when the browser gives it: the desktop app does, a browser only once
 * the page has been allowed the microphone. Without it there's one equaliser for the browser.
 */

type Device = { kind: string; deviceId: string; label: string }

/** The default output's name, from the browser's list of devices (null: not given). */
export function outputName(devices: Device[]): string | null {
  const outputs = devices.filter((d) => d.kind === 'audiooutput')
  const device = outputs.find((d) => d.deviceId === 'default') ?? (outputs.length === 1 ? outputs[0] : undefined)
  // (Chrome names it "Default - MacBook Air Speakers (Built-in)"; Linux's can be just "Default".)
  const name = device?.label.replace(/^default\b\s*(-\s*)?/i, '').trim()
  return name || null
}

/** Follow the output: now, and whenever a device comes or goes (headphones plugged in). */
export function followOutput(): () => void {
  const media = typeof navigator === 'undefined' ? undefined : navigator.mediaDevices
  if (!media?.enumerateDevices) return () => undefined
  let stopped = false
  const look = () =>
    void media
      .enumerateDevices()
      .then((devices) => !stopped && setOutput(outputName(devices)))
      .catch(() => undefined)
  look()
  media.addEventListener?.('devicechange', look)
  return () => {
    stopped = true
    media.removeEventListener?.('devicechange', look)
  }
}
