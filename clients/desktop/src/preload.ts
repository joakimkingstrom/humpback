/**
 * The only code that runs inside the app's window. On your server's pages it gives Play the
 * bridge (`window.plekstender.native`); on the connect screen, the two calls that screen needs.
 *
 * Sandboxed: it can load nothing but Electron's own parts, so the channels' names are written
 * out here (preload.test.ts checks they match bridge.ts) and bridge.ts is only used for types.
 */
import { contextBridge, ipcRenderer } from 'electron'
import type { Command, NativeBridge, NowPlaying } from './bridge'

const CHANNEL = {
  nowPlaying: 'plekstender:now-playing',
  command: 'plekstender:command',
  connect: 'plekstender:connect',
  connectInfo: 'plekstender:connect-info',
}
const BRIDGE_VERSION = 1

// (The app's version comes in on the command line: the sandbox has no other way to read it.)
const app = process.argv.find((a) => a.startsWith('--plekstender-app='))?.slice('--plekstender-app='.length) ?? '0.0.0'

if (location.protocol === 'file:') {
  contextBridge.exposeInMainWorld('plekstenderDesktop', {
    /** Connect to the server at this address; resolves with an error message, or null once
     * the app is on its way there. */
    connect: (address: string): Promise<string | null> => ipcRenderer.invoke(CHANNEL.connect, address),
    /** The address saved and why the screen's showing (a first start, or the server didn't answer). */
    info: (): Promise<{ server: string | null; problem: string | null; app: string }> => ipcRenderer.invoke(CHANNEL.connectInfo),
  })
} else {
  const native: NativeBridge = {
    version: BRIDGE_VERSION,
    platform: process.platform as NativeBridge['platform'],
    app,
    nowPlaying: (now: NowPlaying | null) => ipcRenderer.send(CHANNEL.nowPlaying, now),
    onCommand(listener: (command: Command) => void) {
      const handler = (_: unknown, command: Command) => listener(command)
      ipcRenderer.on(CHANNEL.command, handler)
      return () => {
        ipcRenderer.removeListener(CHANNEL.command, handler)
      }
    },
  }
  contextBridge.exposeInMainWorld('plekstender', { native })
}
