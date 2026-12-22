/**
 * The name this computer goes by, so your server can say which of your players is which
 * ("Humpback on Studio Mac"): a Mac's own name (as in its Sharing settings), else its host
 * name. Sent to your server only, with each request (the X-Humpback-Device header).
 */
import { execFile } from 'node:child_process'
import { hostname } from 'node:os'

type Run = (command: string, args: string[]) => Promise<string>

const run: Run = (command, args) =>
  new Promise((resolve, reject) =>
    execFile(command, args, { timeout: 2000 }, (error, out) => (error ? reject(error) : resolve(String(out)))),
  )

/** A host name as people say it: without the ".local" a Mac's has, and trimmed. */
export function plainHost(name: string): string {
  return name.trim().replace(/\.local\.?$/i, '')
}

/** This computer's name, or null when it has none to give. */
export async function deviceName(system: string = process.platform, ask: Run = run, host: () => string = hostname): Promise<string | null> {
  if (system === 'darwin') {
    try {
      const named = (await ask('scutil', ['--get', 'ComputerName'])).trim()
      if (named) return named
    } catch {
      // (Then the host name.)
    }
  }
  return plainHost(host()) || null
}

/** The header's value: the name URL-encoded (a header carries plain ASCII only). */
export const deviceHeader = (name: string) => encodeURIComponent(name.slice(0, 60))
