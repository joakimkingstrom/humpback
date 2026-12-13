import { useId, useState } from 'react'
import { errorMessage } from '../api/client'
import { useGigSharing, useSetGigSharing } from '../api/live'
import { OwnGigDialog } from './OwnGigDialog'
import { Switch } from './Switch'
import { Button, Card, Help, Notice, Spinner } from './ui'

const NAMES: Record<string, string> = {
  own: 'Gigs you add yourself',
  calendar: 'Gigs from your calendar links',
  jambase: 'Gigs from JamBase',
  ticketmaster: 'Gigs from Ticketmaster',
  datathistle: 'Gigs from Data Thistle',
}

/**
 * Your own gigs and what you share: add a gig, choose which sources' gigs go to other
 * servers (any of them: a gig service's terms are told, and it's your call; a gig's own share
 * button still wins), and whether you see what theirs shared.
 */
export function GigSharingCard() {
  const sharing = useGigSharing()
  const set = useSetGigSharing()
  const [adding, setAdding] = useState(false)
  const label = useId()
  const now = sharing.data
  const chosen = (now?.sources ?? []).filter((s) => s.shared).map((s) => s.source)
  // Your own and your calendars' always; a gig service's once it has found you something.
  const may = (now?.sources ?? []).filter((s) => s.may_share && (!s.caution || s.gigs > 0 || s.shared))
  return (
    <Card help="Know of a gig that isn’t listed? Add it, and share it with other servers if you like." title="Your gigs and sharing">
      <div className="space-y-3 text-sm">
        <Button onClick={() => setAdding(true)}>Add a gig</Button>
        {sharing.isPending ? (
          <Spinner small />
        ) : sharing.isError ? (
          <Notice tone="error">{errorMessage(sharing.error)}</Notice>
        ) : (
          now && (
            <div className="space-y-3 border-t border-border pt-3">
              <p className="font-medium">Share with other servers</p>
              {may.map((source) => (
                <div key={source.source} className="flex items-start gap-3">
                  <Switch
                    on={source.shared}
                    onChange={(on) =>
                      set.mutate({
                        sources: on ? [...chosen, source.source] : chosen.filter((name) => name !== source.source),
                        from_network: now.from_network,
                      })
                    }
                    labelledBy={`${label}-${source.source}`}
                    disabled={set.isPending}
                  />
                  <span>
                    <span id={`${label}-${source.source}`} className="block font-medium">
                      {source.caution ? (
                        (NAMES[source.source] ?? source.source)
                      ) : (
                        <Help text={source.why}>{NAMES[source.source] ?? source.source}</Help>
                      )}
                    </span>
                    <span className={`block text-xs ${source.caution ? 'text-warn' : 'text-muted'}`}>
                      {source.caution && `${source.why} `}
                      {source.gigs === 1 ? '1 upcoming.' : `${source.gigs} upcoming.`}
                    </span>
                  </span>
                </div>
              ))}
              <p className="text-xs text-muted">
                The share button on a gig decides for that gig, whatever is chosen here. What goes out is who plays, when and where: nothing
                about you.
              </p>
              {!now.server_on && <Notice tone="warn">This server’s admin has turned sharing gigs off: nothing goes out for now.</Notice>}
              {now.server_on && !now.network_on && (
                <p className="text-xs text-muted">
                  {now.friends_on
                    ? 'This server isn’t taking part in humpback.network: gigs go out and come in only between it and the servers it’s paired with.'
                    : 'This server isn’t taking part in humpback.network, so nothing goes out or comes in yet.'}
                </p>
              )}
              <div className="flex items-start gap-3 border-t border-border pt-3">
                <Switch
                  on={now.from_network}
                  onChange={(on) => set.mutate({ sources: chosen, from_network: on })}
                  labelledBy={`${label}-network`}
                  disabled={set.isPending}
                />
                <span>
                  <span id={`${label}-network`} className="block font-medium">
                    <Help text="By artists you listen to, near you. Which those are is worked out here; nobody is asked.">
                      Show gigs other servers shared
                    </Help>
                  </span>
                </span>
              </div>
              {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
            </div>
          )
        )}
      </div>
      {adding && <OwnGigDialog onClose={() => setAdding(false)} />}
    </Card>
  )
}
