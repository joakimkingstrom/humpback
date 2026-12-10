import { useState } from 'react'
import { useLocation } from 'react-router'
import { useServers } from '../api/hooks'
import { closeGetStarted, useGetStartedAsked } from '../getStarted'
import { ServersPage } from '../pages/ServersPage'
import { Dialog } from './Dialog'
import { Button, Notice } from './ui'

/**
 * Get started: until someone has a Plex server connected with a music library picked, a window
 * asks them to, with the same choices as Settings (connect a server, tick its music
 * libraries). It opens by itself once a visit (Later puts it off till the next), and from the
 * library pages' "Get started" button.
 */

const LATER = 'humpback-get-started-later'

export function GetStarted() {
  const servers = useServers()
  const { pathname } = useLocation()
  const asked = useGetStartedAsked()
  const ready = Boolean(servers.data?.some((s) => s.music_section_keys.length > 0))
  const [later, setLater] = useState(() => Boolean(sessionStorage.getItem(LATER)))
  // Open by itself once the servers are known and none has a library (unless put off this
  // visit; not on Settings, where the same choices are), or when asked; then it stays open,
  // saying so when a library's picked, till it's closed.
  const [open, setOpen] = useState(false)
  const wanted = asked || (servers.isSuccess && !ready && pathname !== '/settings' && !later)
  if (wanted && !open) setOpen(true)
  if (!open) return null
  const done = ready
  const close = () => {
    closeGetStarted()
    setOpen(false)
    if (!ready) {
      sessionStorage.setItem(LATER, '1')
      setLater(true)
    }
  }
  return (
    <Dialog
      title="Get started"
      subtitle="Point Humpback at your music folder, or connect a Plex server and pick its music library: everything works from that."
      onClose={close}
      panelClassName="max-h-[90dvh] w-full max-w-4xl"
    >
      <div className="space-y-4">
        <ServersPage bare />
        {done && <Notice>All set. Your library is being read now: it fills in as it goes.</Notice>}
        <div className="flex justify-end">
          <Button variant={done ? 'primary' : 'ghost'} onClick={close}>
            {done ? 'Done' : 'Later'}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
