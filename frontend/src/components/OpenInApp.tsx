import { platform } from '../install'
import { buttonClass } from './looks'
import { Tooltip } from './Tooltip'

/** A public link's page (`live`: a broadcast's) as the apps take it: `humpback://shared?link=…`. */
export function appLink(token: string, origin = location.origin, live = false): string {
  return `humpback://shared?${new URLSearchParams({ link: `${origin}/${live ? 'live' : 's'}/${token}` })}`
}

/** Whether there's an app to open a link in here: not on Android, and not in the desktop app
 * itself (where this page shows in a window of its own). A broadcast opens in the iPhone app only. */
function hasApp(live: boolean): boolean {
  if (live) return platform() === 'ios'
  return platform() !== 'android' && !navigator.userAgent.includes('HumpbackDesktop')
}

/** On a public link's page: open it in the desktop or iPhone app. A browser can't tell whether
 * the app's installed, so it's a button, never opened by itself. */
export function OpenInApp({ token, live = false, className = '' }: { token: string; live?: boolean; className?: string }) {
  if (!hasApp(live)) return null
  return (
    <Tooltip content={live ? 'For the iPhone app, if you have it' : 'For the desktop or iPhone app, if you have it'}>
      <a href={appLink(token, location.origin, live)} className={`${buttonClass('secondary', 'sm', true)} ${className}`}>
        Open in Humpback
      </a>
    </Tooltip>
  )
}
