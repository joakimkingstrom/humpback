import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { BRIDGE_VERSION, CHANNEL } from './bridge'

// The preload can't load bridge.ts (it's sandboxed), so it writes the names out: the same ones.
describe('the preload', () => {
  const preload = readFileSync(join(__dirname, 'preload.ts'), 'utf8')
  it('uses the bridge’s channels and version', () => {
    for (const [name, channel] of Object.entries(CHANNEL)) expect(preload).toContain(`${name}: '${channel}'`)
    expect(preload).toContain(`const BRIDGE_VERSION = ${BRIDGE_VERSION}`)
  })
  it('loads nothing but Electron (types aside)', () => {
    const imports = [...preload.matchAll(/^import (type )?.* from '([^']+)'/gm)].filter((m) => !m[1]).map((m) => m[2])
    expect(imports).toEqual(['electron'])
  })
})
