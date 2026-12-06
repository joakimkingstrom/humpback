/**
 * Updating itself. The app's releases are in the server's repository, tagged `desktop-v<version>`
 * and never marked latest (that's the server's), so electron-updater's own GitHub lookup (the
 * latest release) can't find them. The app finds its newest release itself, from GitHub's list,
 * and electron-updater then updates from that release's files (latest.yml and the installers).
 */

export const REPOSITORY = 'joakimkingstrom/plekstender'
export const RELEASES_API = `https://api.github.com/repos/${REPOSITORY}/releases?per_page=50`
/** Where a release's files are: electron-updater's "generic" feed. */
export const feedFor = (tag: string) => `https://github.com/${REPOSITORY}/releases/download/${tag}`

/** How often to look, after the first look shortly after starting. */
export const EVERY = 6 * 60 * 60 * 1000

export type Release = { version: string; tag: string; page: string }

/** What the tray and the menu say about updates. */
export type UpdateState =
  | { kind: 'idle' }
  | { kind: 'downloading'; version: string }
  /** Downloaded: installed on quitting, or now with a restart. */
  | { kind: 'ready'; version: string }
  /** Out, but this copy can't update itself (an unsigned Mac app, a .deb without rights):
   * the release's page, to download it. */
  | { kind: 'download'; version: string; page: string }

const TAG = /^desktop-v(\d+)\.(\d+)\.(\d+)$/
const VERSION = /^(\d+)\.(\d+)\.(\d+)$/

/** -1, 0 or 1, for two plain versions (1.2.3; anything else counts as 0.0.0). */
export function compareVersions(a: string, b: string): number {
  const parts = (v: string) => (VERSION.exec(v) ?? [0, 0, 0, 0]).slice(1).map(Number)
  const [x, y] = [parts(a), parts(b)]
  for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] > y[i] ? 1 : -1
  return 0
}

/** The newest published desktop release in GitHub's list, if it's newer than `current`. Drafts,
 * pre-releases and the server's releases are passed over. */
export function newerRelease(list: unknown, current: string): Release | null {
  if (!Array.isArray(list)) return null
  let best: Release | null = null
  for (const item of list) {
    if (!item || typeof item !== 'object') continue
    const r = item as { tag_name?: unknown; draft?: unknown; prerelease?: unknown; html_url?: unknown }
    if (r.draft || r.prerelease || typeof r.tag_name !== 'string') continue
    const m = TAG.exec(r.tag_name)
    if (!m) continue
    const version = `${m[1]}.${m[2]}.${m[3]}`
    if (best && compareVersions(version, best.version) <= 0) continue
    const page =
      typeof r.html_url === 'string' && r.html_url.startsWith(`https://github.com/${REPOSITORY}/`)
        ? r.html_url
        : `https://github.com/${REPOSITORY}/releases/tag/${r.tag_name}`
    best = { version, tag: r.tag_name, page }
  }
  return best && compareVersions(best.version, current) > 0 ? best : null
}

/** The menu's line for the state (null: nothing to say). */
export function updateLabel(state: UpdateState): string | null {
  switch (state.kind) {
    case 'idle':
      return null
    case 'downloading':
      return `Downloading Plekstender ${state.version}…`
    case 'ready':
      return `Restart to update to ${state.version}`
    case 'download':
      return `Download Plekstender ${state.version}…`
  }
}
